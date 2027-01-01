"""F-024: gate evidence is visible through the console API (task detail + summary)."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from molt import api, summary
from molt.config import Settings
from molt.ledger import Ledger


class _Case(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="molt-gates-obsv-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        state = self.tmp / "state"
        state.mkdir(parents=True, exist_ok=True)
        self.settings = Settings(
            repo_root=self.tmp,
            state_dir=state,
            ledger_path=str(state / "ledger.sqlite"),
            requirements_dir=self.tmp / "requirements",
            llm_budget_max=60,
        )
        self.led = Ledger(self.settings.ledger_path)
        self.addCleanup(self.led.close)

    def _task(self) -> int:
        md = self.tmp / "requirements" / "REQ-G-1.md"
        md.parent.mkdir(parents=True, exist_ok=True)
        md.write_text("# REQ-G-1\n", encoding="utf-8")
        self.led.add_requirement(
            {"req_id": "REQ-G-1", "title": "gate obs", "source": "manual", "acceptance": ["a1"], "md_path": str(md)}
        )
        req = self.led.rows("SELECT * FROM requirements WHERE req_id = ?", ("REQ-G-1",))[0]
        return self.led.add_task(req["id"], "t", "i", status="rejected")


class GateStatsTest(_Case):
    def test_counts_ran_and_rejected_per_action(self):
        self.led.audit("steward", "proof_gate", "task:1", {"ok": True, "reason": ""})
        self.led.audit("steward", "proof_gate", "task:2", {"ok": False, "reason": "weak proof", "skipped": ""})
        self.led.audit("steward", "proof_gate", "task:3", {"ok": True, "reason": "", "skipped": "no base sha"})
        self.led.audit("steward", "web_gate", "task:4", {"ok": False, "reason": "web static gate"})
        self.led.audit("steward", "second_opinion", "task:5", {"available": True, "satisfied": False})
        self.led.audit("steward", "second_opinion", "task:6", {"available": False, "satisfied": False})
        stats = summary.gate_stats(self.led)
        self.assertEqual(stats["proof_gate"], {"ran": 3, "rejected": 1})
        self.assertEqual(stats["web_gate"], {"ran": 1, "rejected": 1})
        self.assertEqual(stats["second_opinion"], {"ran": 2, "rejected": 1})

    def test_summary_carries_the_gate_block(self):
        self.led.audit("steward", "proof_gate", "task:1", {"ok": False, "reason": "weak proof"})
        payload = summary.collect_summary(self.settings)
        self.assertEqual(payload["budget"]["gates"]["proof_gate"], {"ran": 1, "rejected": 1})


class TaskGatesApiTest(_Case):
    def test_task_detail_lists_gate_events_newest_first(self):
        task_id = self._task()
        self.led.audit("steward", "proof_gate", f"task:{task_id}", {"ok": False, "reason": "weak proof"})
        self.led.audit(
            "steward",
            "second_opinion",
            f"task:{task_id}",
            {"available": True, "satisfied": False, "summary": "断言被弱化"},
        )
        self.led.audit("steward", "web_gate", f"task:{task_id}", {"ok": True, "reason": "", "built_out": ""})
        self.led.audit("steward", "task_created", f"task:{task_id}", {"req_id": "REQ-G-1"})
        payload = api.get_task(self.settings, task_id)
        actions = [item["action"] for item in payload["gates"]]
        self.assertEqual(actions, ["web_gate", "second_opinion", "proof_gate"])
        by_action = {item["action"]: item for item in payload["gates"]}
        self.assertIs(by_action["proof_gate"]["ok"], False)
        self.assertIn("weak proof", by_action["proof_gate"]["summary"])
        self.assertIs(by_action["second_opinion"]["ok"], False)
        self.assertIs(by_action["web_gate"]["ok"], True)
        self.assertNotIn("task_created", actions)

    def test_task_without_gate_events_has_an_empty_list(self):
        task_id = self._task()
        payload = api.get_task(self.settings, task_id)
        self.assertEqual(payload["gates"], [])


if __name__ == "__main__":
    unittest.main()
