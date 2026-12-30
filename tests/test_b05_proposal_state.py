"""B-05 proposal state machine: CAS, single-flight, cooldown, max_generation, rollback rules."""

from __future__ import annotations

import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from molt import revision_proposer, steward
from molt.config import Settings
from molt.ledger import Ledger


class FakeSplitClient:
    def __init__(self):
        self.calls = 0

    def complete_json(self, system, user, **kwargs):
        self.calls += 1
        return {
            "steps": [
                {
                    "title": "slice one",
                    "motivation": "m",
                    "acceptance": ["accept a1"],
                    "change_points": ["src/molt/planner.py"],
                    "priority": "high",
                }
            ]
        }


class ProposalStateMachineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = str(Path(self.tmp.name) / "ledger.sqlite")
        self.led = Ledger(self.path)
        self.addCleanup(self.led.close)
        self.now = datetime(2026, 12, 24, 10, 0, 0, tzinfo=timezone.utc)

    def test_cas_transition_and_single_flight(self):
        machine = revision_proposer.ProposalStateMachine(self.led, max_generation=3, cooldown_seconds=0)
        claim = machine.try_begin("split:REQ-A", payload={"parent": "REQ-A"}, now=self.now)
        self.assertTrue(claim["allowed"])
        self.assertEqual(claim["generation"], 1)
        pid = claim["proposal_id"]
        # second begin while active is refused single-flight
        again = machine.try_begin("split:REQ-A", now=self.now)
        self.assertFalse(again["allowed"])
        self.assertEqual(again["reason"], "single_flight")
        # CAS: expected status mismatch refuses the edge
        self.assertFalse(machine.transition(pid, "evaluated_pass", expected="proposed", now=self.now))
        self.assertTrue(machine.transition(pid, "evaluating", expected="proposed", now=self.now))
        self.assertFalse(machine.transition(pid, "evaluating", expected="proposed", now=self.now))
        self.assertTrue(machine.transition(pid, "evaluated_pass", expected="evaluating", now=self.now))
        self.assertFalse(machine.transition(pid, "promoted", expected="evaluated_pass", now=self.now))
        self.assertTrue(machine.promote(pid, expected="evaluated_pass", now=self.now))
        row = machine.proposals("split:REQ-A")[0]
        self.assertEqual(row["status"], "promoted")
        self.assertEqual(int(row["active"]), 1)

    def test_cooldown_blocks_retry_until_window_passes(self):
        machine = revision_proposer.ProposalStateMachine(self.led, max_generation=3, cooldown_seconds=3600)
        first = machine.try_begin("node:F-001", now=self.now)
        self.assertTrue(first["allowed"])
        self.assertTrue(machine.transition(first["proposal_id"], "rejected", expected="proposed", now=self.now))
        blocked = machine.try_begin("node:F-001", now=self.now + timedelta(seconds=60))
        self.assertFalse(blocked["allowed"])
        self.assertEqual(blocked["reason"], "cooldown")
        self.assertGreater(blocked.get("retry_after", 0), 0)
        later = machine.try_begin("node:F-001", now=self.now + timedelta(seconds=3601))
        self.assertTrue(later["allowed"])
        self.assertEqual(later["generation"], 2)

    def test_max_generation_stops_new_proposals(self):
        machine = revision_proposer.ProposalStateMachine(self.led, max_generation=2, cooldown_seconds=0)
        for expected_gen in (1, 2):
            claim = machine.try_begin("node:F-002", now=self.now)
            self.assertTrue(claim["allowed"])
            self.assertEqual(claim["generation"], expected_gen)
            self.assertTrue(
                machine.transition(claim["proposal_id"], "rejected", expected="proposed", now=self.now)
            )
        denied = machine.try_begin("node:F-002", now=self.now)
        self.assertFalse(denied["allowed"])
        self.assertEqual(denied["reason"], "max_generation")
        self.assertEqual(denied["generation"], 2)

    def test_rollback_only_current_active_and_does_not_consume_generation(self):
        machine = revision_proposer.ProposalStateMachine(self.led, max_generation=2, cooldown_seconds=0)
        key = "node:F-003"

        def make_promoted(now):
            claim = machine.try_begin(key, now=now)
            self.assertTrue(claim["allowed"], claim)
            pid = claim["proposal_id"]
            machine.transition(pid, "evaluating", expected="proposed", now=now)
            machine.transition(pid, "evaluated_pass", expected="evaluating", now=now)
            self.assertTrue(machine.promote(pid, expected="evaluated_pass", now=now))
            return pid, claim["generation"]

        pid1, gen1 = make_promoted(self.now)
        result = machine.rollback(pid1, now=self.now)
        self.assertTrue(result["ok"])
        # rolled_back does not consume a generation: the next proposal reuses generation 1
        pid2, gen2 = make_promoted(self.now + timedelta(seconds=10))
        self.assertEqual(gen1, 1)
        self.assertEqual(gen2, 1)
        # rollback of a not-currently-active (superseded) proposal is refused
        stale = machine.rollback(pid1, now=self.now + timedelta(seconds=20))
        self.assertFalse(stale["ok"])
        self.assertEqual(stale["reason"], "not_promoted")
        # promote a second generation, superseding pid2; pid2 is no longer current active
        pid3, gen3 = make_promoted(self.now + timedelta(seconds=30))
        self.assertEqual(gen3, 2)
        superseded = machine.rollback(pid2, now=self.now + timedelta(seconds=40))
        self.assertFalse(superseded["ok"])
        self.assertEqual(superseded["reason"], "not_current_active")
        current = machine.rollback(pid3, now=self.now + timedelta(seconds=50))
        self.assertTrue(current["ok"])
        # generation counter freed again -> next reuses 2
        _, gen4 = make_promoted(self.now + timedelta(seconds=60))
        self.assertEqual(gen4, 2)
        # max_generation counts 2 consumed generations (gen1 active + gen2 active) -> denied
        denied = machine.try_begin(key, now=self.now + timedelta(seconds=70))
        self.assertFalse(denied["allowed"])
        self.assertEqual(denied["reason"], "max_generation")

    def test_concurrent_triggers_create_only_one_proposal(self):
        results: list[dict] = []
        barrier = threading.Barrier(4)

        def worker() -> None:
            led = Ledger(self.path)
            try:
                machine = revision_proposer.ProposalStateMachine(led, max_generation=3, cooldown_seconds=3600)
                barrier.wait(timeout=5)
                results.append(machine.try_begin("node:F-RACE", now=self.now))
            finally:
                led.close()

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        allowed = [item for item in results if item["allowed"]]
        refused = [item for item in results if not item["allowed"]]
        self.assertEqual(len(allowed), 1)
        self.assertEqual(len(refused), 3)
        self.assertTrue(all(item["reason"] == "single_flight" for item in refused))
        rows = revision_proposer.ProposalStateMachine(self.led).proposals("node:F-RACE")
        self.assertEqual(len(rows), 1)


class SplitProposalWiringTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.state = self.repo / "state"
        self.state.mkdir()
        self.settings = Settings(
            repo_root=self.repo,
            requirements_dir=self.repo / "requirements",
            state_dir=self.state,
            ledger_path=str(self.state / "ledger.sqlite"),
            llm_api_key="test",
        )
        self.led = Ledger(self.settings.ledger_path)
        self.addCleanup(self.led.close)
        self.led.add_requirement(
            {
                "req_id": "REQ-BIG",
                "title": "big requirement",
                "source": "arxiv",
                "priority": "high",
                "status": "proposed",
                "motivation": "m",
                "acceptance": ["a1", "a2", "a3"],
                "change_points": ["c1", "c2", "c3"],
            }
        )

    def _req(self):
        return self.led.rows("SELECT * FROM requirements WHERE req_id = 'REQ-BIG'")[0]

    def test_split_claims_proposal_deploy_promotes_and_rollback_frees_generation(self):
        client = FakeSplitClient()
        children = steward.split_requirement(self.settings, self.repo, self.led, self._req(), client, lambda _m: None)
        self.assertEqual(children, ["REQ-BIG-s1"])
        row = revision_proposer.ProposalStateMachine(self.led).proposals("split:REQ-BIG")[0]
        self.assertEqual(row["status"], "evaluated_pass")
        self.assertEqual(row["payload"]["children"], ["REQ-BIG-s1"])
        # concurrent trigger is refused single-flight and creates no children
        again = steward.split_requirement(self.settings, self.repo, self.led, self._req(), client, lambda _m: None)
        self.assertEqual(again, [])
        self.assertEqual(client.calls, 1)
        refused = [e for e in self.led.rows("SELECT action, details_json FROM events") if e["action"] == "proposal_refused"]
        self.assertTrue(refused and "single_flight" in refused[-1]["details_json"])
        # promoting via anchor's requirement hook activates it; rollback frees the generation
        machine = revision_proposer.ProposalStateMachine(self.led)
        promoted = machine.promote_for_requirement("REQ-BIG-s1")
        self.assertTrue(promoted["ok"])
        rolled = machine.rollback_for_requirement("REQ-BIG-s1")
        self.assertTrue(rolled["ok"])
        reused = machine.try_begin("split:REQ-BIG", now=datetime.now(timezone.utc) + timedelta(seconds=7200))
        self.assertTrue(reused["allowed"])
        self.assertEqual(reused["generation"], 1)
        self.assertEqual(self.led.rows("SELECT status FROM requirements WHERE req_id = 'REQ-BIG'")[0]["status"], "split")

    def test_split_refused_after_max_generation_failures(self):
        client = FakeSplitClient()
        for _attempt in range(3):
            req = dict(self._req())
            children = steward.split_requirement(self.settings, self.repo, self.led, req, client, lambda _m: None)
            self.assertTrue(children)
            self.led.set_requirement_status(req["req_id"], "proposed")
            machine = revision_proposer.ProposalStateMachine(self.led)
            machine.reject_for_requirement(children[0], reason="test_fail")
            # expire cooldown by rewriting timestamps backwards
            self.led.conn.execute("UPDATE proposals SET updated_at = '2020-01-01T00:00:00+00:00'")
            self.led.conn.commit()
        self.assertEqual(client.calls, 3)
        refused_request = steward.split_requirement(
            self.settings, self.repo, self.led, dict(self._req()), client, lambda _m: None
        )
        self.assertEqual(refused_request, [])
        self.assertEqual(client.calls, 3)
        events = [e for e in self.led.rows("SELECT action, details_json FROM events") if e["action"] == "proposal_refused"]
        self.assertIn("max_generation", events[-1]["details_json"])


if __name__ == "__main__":
    unittest.main()
