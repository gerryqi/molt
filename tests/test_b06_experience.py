"""B-06 three-layer experience memory: episode -> lesson -> workflow, decay, conflicts."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from molt import artisan, experience, memory_gate
from molt.ledger import Ledger


class ExperienceLayersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.led = Ledger(str(Path(self.tmp.name) / "ledger.sqlite"))
        self.addCleanup(self.led.close)
        self.now = datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone.utc)

    def _rows(self, kind: str) -> list[dict]:
        return self.led.rows("SELECT * FROM knowledge WHERE kind = ? ORDER BY id", (kind,))

    def test_episode_is_never_injected(self):
        result = experience.record_episode(
            self.led, "task #1 failed: tests failed", key="req:REQ-1", evidence_id="task:1", now=self.now
        )
        self.assertTrue(result["created"])
        self.assertFalse(result["promoted"])
        self.assertEqual(experience.layer_of(self._rows("episode")[0]), "episode")
        self.assertEqual(self.led.recent_prompt_knowledge(10, now=self.now), [])
        self.assertEqual(ledger_safe(self.led, now=self.now), [])
        gate = memory_gate.filter_injectable(self._rows("episode"))
        self.assertEqual(gate["injectable"], [])
        self.assertEqual(gate["quarantined"][0]["cause"], "episode_layer")
        prepared = artisan.prepare_knowledge(self.led, self.led.get_meta("active_version", ""))
        self.assertEqual(prepared, [])
        # annotate marks episode as not prompt-safe
        info = experience.annotate(self._rows("episode")[0], self.now)
        self.assertEqual(info["layer"], "episode")
        self.assertFalse(info["prompt_safe"])

    def test_lesson_requires_two_independent_evidence_and_auto_promotes(self):
        first = experience.record_episode(
            self.led, "REQ-1 failed on task 1", key="req:REQ-1", evidence_id="task:1", source="steward", now=self.now
        )
        self.assertFalse(first["promoted"])
        self.assertEqual(self._rows("lesson"), [])
        # direct lesson claim with a single evidence is rejected (not enough evidence)
        refused = experience.record_lesson(
            self.led, "single evidence lesson", key="req:REQ-2", evidence_ids=["task:9"], source="steward", now=self.now
        )
        self.assertFalse(refused["created"])
        self.assertEqual(refused["reason"], "insufficient_evidence")
        self.assertEqual(self._rows("lesson"), [])
        second = experience.record_episode(
            self.led, "REQ-1 failed on task 2", key="req:REQ-1", evidence_id="task:2", source="steward", now=self.now
        )
        self.assertTrue(second["promoted"])
        self.assertEqual(second["promotion"]["to"], "lesson")
        lessons = self._rows("lesson")
        self.assertEqual(len(lessons), 1)
        self.assertEqual(lessons[0]["kind"], "lesson")
        self.assertIn("evidence:2", lessons[0]["refs"])
        # lesson is now prompt-safe (trust internal_verified + fresh)
        prompt = self.led.recent_prompt_knowledge(10, now=self.now)
        self.assertEqual([row["kind"] for row in prompt], ["lesson"])
        self.assertIn("lesson", [memory_gate.filter_injectable(lessons)["injectable"][0]["kind"]])

    def test_promote_pending_is_quiet_once_lesson_exists(self):
        for index in (1, 2):
            experience.record_episode(
                self.led, f"REQ-9 failed {index}", key="req:REQ-9", evidence_id=f"task:{index}",
                source="steward", now=self.now,
            )
        self.assertEqual(len(self._rows("lesson")), 1)
        # a later tick must not report the same lesson as freshly promoted (steward logs every 2 s)
        self.assertEqual(experience.promote_pending(self.led, now=self.now), [])

    def test_operator_single_evidence_promotes_immediately(self):
        result = experience.record_episode(
            self.led, "operator observed recovery", key="req:REQ-3", evidence_id="op:1", source="operator", now=self.now
        )
        self.assertTrue(result["promoted"])
        lessons = self._rows("lesson")
        self.assertEqual(len(lessons), 1)
        self.assertEqual(lessons[0]["trust"], "operator")

    def test_workflow_upgrade_after_four_evidence(self):
        for index in range(1, 5):
            result = experience.record_episode(
                self.led,
                f"REQ-4 failure trace {index}",
                key="req:REQ-4",
                evidence_id=f"task:{index}",
                source="steward",
                now=self.now,
            )
        self.assertEqual(result["promotion"]["to"], "workflow")
        self.assertEqual(len(self._rows("lesson")), 1)
        workflows = self._rows("workflow")
        self.assertEqual(len(workflows), 1)
        self.assertIn("evidence:4", workflows[0]["refs"])
        prompt_kinds = {row["kind"] for row in self.led.recent_prompt_knowledge(10, now=self.now)}
        self.assertEqual(prompt_kinds, {"lesson", "workflow"})

    def test_expired_and_decayed_entries_stop_being_injected(self):
        # expired via expires_at
        expired_id = self.led.add_knowledge(
            "expired lesson body",
            kind="lesson",
            source="operator",
            expires_at=(self.now - timedelta(days=1)).isoformat(timespec="seconds"),
        )
        expired_row = self.led.rows("SELECT * FROM knowledge WHERE id = ?", (expired_id,))[0]
        self.assertEqual(experience.decay_state(expired_row, self.now), "expired")
        self.assertFalse(experience.annotate(expired_row, self.now)["prompt_safe"])
        gate = memory_gate.filter_injectable([expired_row])
        self.assertEqual(gate["injectable"], [])
        self.assertEqual(gate["expired"][0]["cause"], "decay_expired")
        self.assertEqual(self.led.recent_prompt_knowledge(10, now=self.now), [])
        # decayed by TTL: lesson older than 30 days -> expired; 20 days -> stale (still injectable)
        old_id = self.led.add_knowledge("old lesson body", kind="lesson", source="operator")
        self.led.conn.execute(
            "UPDATE knowledge SET created_at = ? WHERE id = ?",
            ((self.now - timedelta(days=35)).isoformat(timespec="seconds"), old_id),
        )
        stale_id = self.led.add_knowledge("stale lesson body", kind="lesson", source="operator")
        self.led.conn.execute(
            "UPDATE knowledge SET created_at = ? WHERE id = ?",
            ((self.now - timedelta(days=20)).isoformat(timespec="seconds"), stale_id),
        )
        self.led.conn.commit()
        old_row = self.led.rows("SELECT * FROM knowledge WHERE id = ?", (old_id,))[0]
        stale_row = self.led.rows("SELECT * FROM knowledge WHERE id = ?", (stale_id,))[0]
        self.assertEqual(experience.decay_state(old_row, self.now), "expired")
        self.assertEqual(experience.decay_state(stale_row, self.now), "stale")
        prompt_ids = [row["id"] for row in self.led.recent_prompt_knowledge(10, now=self.now)]
        self.assertNotIn(old_id, prompt_ids)
        self.assertNotIn(expired_id, prompt_ids)
        self.assertIn(stale_id, prompt_ids)
        annotated = {row["id"]: row for row in experience.annotate_rows(self.led, [old_row, stale_row], now=self.now)}
        self.assertFalse(annotated[old_id]["prompt_safe"])
        self.assertTrue(annotated[stale_id]["prompt_safe"])
        self.assertEqual(annotated[stale_id]["decay_state"], "stale")

    def test_conflict_queue_and_resolution(self):
        first = experience.record_lesson(
            self.led,
            "retry the request twice before failing",
            key="req:REQ-C",
            evidence_ids=["task:1", "task:2"],
            source="steward",
            now=self.now,
        )
        self.assertTrue(first["created"])
        second = experience.record_workflow(
            self.led,
            "retry once and escalate instead",
            key="req:REQ-C",
            evidence_ids=["t1", "t2", "t3", "t4"],
            source="steward",
            now=self.now,
        )
        self.assertTrue(second["created"])
        conflicts = experience.list_conflicts(self.led)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["topic"], "req:REQ-C")
        self.assertEqual(conflicts[0]["old_id"], first["knowledge_id"])
        self.assertEqual(conflicts[0]["new_id"], second["knowledge_id"])
        annotated = experience.annotate_rows(self.led, self._rows("lesson") + self._rows("workflow"), now=self.now)
        self.assertTrue(any(row["conflict_open"] == 1 for row in annotated))
        resolved = experience.resolve_conflicts(self.led)
        self.assertEqual(resolved, 1)
        self.assertEqual(experience.list_conflicts(self.led), [])
        # workflow outranks lesson, so the workflow row wins resolution
        resolved_events = [e for e in self.led.rows("SELECT action, details_json FROM events") if e["action"] == "experience_conflict_resolved"]
        self.assertTrue(resolved_events and '"winner": "new"' in resolved_events[-1]["details_json"])

    def test_internal_prefix_is_skipped(self):
        skipped = experience.record_episode(
            self.led, "internal eval trace", key="req:rsi-eval-1", evidence_id="task:1", source="steward", now=self.now
        )
        self.assertFalse(skipped["created"])
        self.assertEqual(skipped["reason"], "internal_prefix")
        self.assertEqual(self.led.rows("SELECT COUNT(*) AS n FROM knowledge")[0]["n"], 0)


def ledger_safe(led: Ledger, *, now: datetime) -> list[str]:
    return [row["content"] for row in led.recent_prompt_knowledge(10, now=now)]


if __name__ == "__main__":
    unittest.main()
