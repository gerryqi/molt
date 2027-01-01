"""F-022 repeated-failure dispatch hints."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from molt import repeat_failures, steward
from molt.config import Settings
from molt.ledger import Ledger


class _Case(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="molt-repeat-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        state = self.tmp / "state"
        (state / "worktrees").mkdir(parents=True, exist_ok=True)
        (self.tmp / "requirements").mkdir(parents=True, exist_ok=True)
        self.settings = Settings(
            repo_root=self.tmp,
            state_dir=state,
            ledger_path=str(state / "ledger.sqlite"),
            requirements_dir=self.tmp / "requirements",
            llm_budget_max=60,
        )
        self.led = Ledger(self.settings.ledger_path)
        self.addCleanup(self.led.close)
        md = self.tmp / "requirements" / "REQ-R-1.md"
        md.write_text("# REQ-R-1\n", encoding="utf-8")
        self.led.add_requirement(
            {
                "req_id": "REQ-R-1",
                "title": "repeat",
                "source": "manual",
                "source_url": "",
                "priority": "medium",
                "status": "building",
                "md_path": str(md),
                "motivation": "m",
                "acceptance": ["a1"],
                "change_points": ["c1"],
            }
        )
        row = dict(self.led.rows("SELECT * FROM requirements WHERE req_id = ?", ("REQ-R-1",))[0])
        row["acceptance"] = ["a1"]
        row["change_points"] = ["c1"]
        self.req = row

    def fail(self, failure_class: str, status: str = "rejected") -> int:
        tid = self.led.add_task(self.req["id"], "t", "i", status=status)
        self.led.update_task(tid, failure_class=failure_class)
        return tid


class RepeatedClassesTest(_Case):
    def test_two_rejections_of_the_same_class_are_reported(self):
        self.fail("tests_failed")
        self.fail("tests_failed", status="failed")
        self.fail("review_rejected")
        out = repeat_failures.repeated_classes(self.led)
        self.assertEqual([(item["failure_class"], item["count"]) for item in out], [("tests_failed", 2)])

    def test_threshold_is_configurable(self):
        self.fail("tests_failed")
        self.assertEqual(repeat_failures.repeated_classes(self.led), [])
        self.assertEqual(len(repeat_failures.repeated_classes(self.led, threshold=1)), 1)

    def test_failures_outside_the_window_are_ignored(self):
        tid = self.fail("tests_failed")
        old = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat(timespec="seconds")
        self.led.conn.execute("UPDATE tasks SET updated_at = ? WHERE id = ?", (old, tid))
        self.led.conn.commit()
        self.fail("tests_failed")
        self.assertEqual(repeat_failures.repeated_classes(self.led), [])

    def test_rows_from_another_workspace_are_ignored(self):
        self.fail("tests_failed")
        self.fail("tests_failed")
        other = self.led.add_task(self.req["id"], "t", "i", status="rejected", workspace_id="other-ws")
        self.led.update_task(other, failure_class="tests_failed")
        self.assertEqual(repeat_failures.repeated_classes(self.led)[0]["count"], 2)


class HintBlockTest(_Case):
    def test_no_repeat_means_empty_block(self):
        self.assertEqual(repeat_failures.hint_block(self.led), "")

    def test_hint_line_names_class_count_and_countermeasure(self):
        self.fail("rules_rejected")
        self.fail("rules_rejected")
        block = repeat_failures.hint_block(self.led)
        self.assertTrue(block.startswith("重复失败提示"))
        self.assertIn("rules_rejected ×2", block)
        self.assertIn("≤3 文件", block)

    def test_class_without_countermeasure_produces_no_line(self):
        self.fail("weird_class")
        self.fail("weird_class")
        self.assertEqual(repeat_failures.hint_block(self.led), "")


class DispatchHintWiringTest(_Case):
    def test_dispatch_instructions_carry_repeat_hints(self):
        self.fail("tests_failed")
        self.fail("tests_failed")
        tid = steward.create_task_for_requirement(
            self.settings, self.tmp, self.led, self.req, client=None, log=lambda _m: None, feedback="上一次失败: assertion"
        )
        row = self.led.rows("SELECT instructions FROM tasks WHERE id = ?", (tid,))[0]
        self.assertIn("重复失败提示", row["instructions"])
        self.assertIn("tests_failed ×2", row["instructions"])
        actions = [row["action"] for row in self.led.rows("SELECT action FROM events")]
        self.assertIn("repeat_failure_hint", actions)


if __name__ == "__main__":
    unittest.main()
