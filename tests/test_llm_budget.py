"""LLM daily budget: runtime override, day_cap precedence, steward review gating."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from molt import budget, runtime_settings, steward
from molt.config import Settings
from molt.ledger import Ledger


class LlmBudgetConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="molt-budget-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        state = self.tmp / "state"
        state.mkdir(parents=True, exist_ok=True)
        self.settings = Settings(
            repo_root=self.tmp,
            requirements_dir=self.tmp / "requirements",
            state_dir=state,
            ledger_path=str(state / "ledger.sqlite"),
        )
        self.led = Ledger(self.settings.ledger_path)
        self.addCleanup(self.led.close)

    def test_setting_registered_in_budget_group_with_default_120(self):
        item = runtime_settings.BY_KEY["llm.daily_budget"]
        self.assertEqual(item["default"], 120)
        self.assertEqual(item["group"], "budget")
        groups = [g["id"] for g in runtime_settings.list_settings(self.led)["groups"]]
        self.assertIn("budget", groups)

    def test_day_cap_prefers_console_override_then_settings(self):
        self.assertEqual(budget.day_cap(self.settings, self.led), 120)
        self.settings.llm_budget_max = 33
        self.assertEqual(budget.day_cap(self.settings, self.led), 33)
        runtime_settings.update_settings(self.led, {"llm.daily_budget": 7}, "admin")
        self.assertEqual(budget.day_cap(self.settings, self.led), 7)
        self.settings.llm_budget_max = 0  # explicit zero must not fall back to the default
        runtime_settings.reset_settings(self.led, ["llm.daily_budget"], "admin")
        self.assertEqual(budget.day_cap(self.settings, self.led), 0)

    def test_scout_reserve_shields_requirement_production(self):
        runtime_settings.update_settings(self.led, {"scout.llm_reserve": 30}, "admin")
        self.assertEqual(budget.role_cap(self.settings, self.led, "scout"), 120)
        self.assertEqual(budget.role_cap(self.settings, self.led, "artisan"), 90)
        self.assertEqual(budget.role_cap(self.settings, self.led, "steward"), 90)
        self.settings.llm_budget_max = 20  # pool smaller than the reserve -> non-scout gets nothing
        self.assertEqual(budget.role_cap(self.settings, self.led, "artisan"), -1)  # 0 would mean unlimited
        self.assertEqual(budget.role_cap(self.settings, self.led, "scout"), 20)

    def test_zero_cap_means_unlimited_and_overrides_reserve(self):
        runtime_settings.update_settings(self.led, {"llm.daily_budget": 0}, "admin")
        self.assertEqual(budget.day_cap(self.settings, self.led), 0)
        self.assertEqual(budget.role_cap(self.settings, self.led, "scout"), 0)
        self.assertEqual(budget.role_cap(self.settings, self.led, "artisan"), 0)  # unlimited too, reserve ignored
        for _ in range(5):
            self.assertTrue(budget.consume_daily(self.settings, self.led, role="artisan"))

    def test_consume_daily_uses_runtime_cap(self):
        runtime_settings.update_settings(self.led, {"llm.daily_budget": 2}, "admin")
        self.assertTrue(budget.consume_daily(self.settings, self.led))
        self.assertTrue(budget.consume_daily(self.settings, self.led))
        self.assertFalse(budget.consume_daily(self.settings, self.led))


class StewardBudgetGateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="molt-budget-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        state = self.tmp / "state"
        (state / "worktrees").mkdir(parents=True, exist_ok=True)
        (self.tmp / "requirements").mkdir(parents=True, exist_ok=True)
        self.settings = Settings(
            repo_root=self.tmp,
            requirements_dir=self.tmp / "requirements",
            state_dir=state,
            ledger_path=str(state / "ledger.sqlite"),
            llm_budget_max=1,
        )
        self.led = Ledger(self.settings.ledger_path)
        self.addCleanup(self.led.close)
        budget.daily_budget(self.settings.state_dir, 1).consume(1)  # spend the only call

    def test_review_defers_without_calling_llm_when_budget_exhausted(self):
        rid = self.led.add_requirement(
            {"req_id": "REQ-TEST-1", "title": "t", "source": "manual", "status": "building", "acceptance": ["a1"]}
        )
        tid = self.led.add_task(rid, "t", "i", status="done")
        task = dict(self.led.rows("SELECT * FROM tasks WHERE id = ?", (tid,))[0])
        from types import SimpleNamespace

        with mock.patch.object(steward, "review_with_llm") as review_llm, mock.patch.object(
            steward.sandbox, "run_checks", return_value={"ok": True, "output": "ok", "step": "tests"}
        ), mock.patch.object(steward.sandbox, "git", return_value=SimpleNamespace(stdout="")):
            outcome = steward.review_task(
                self.settings, self.settings.repo_root, self.led, task, client=None, log=lambda _m: None
            )
        self.assertEqual(outcome["status"], "deferred")
        self.assertEqual(outcome["reason"], "budget_exhausted")
        review_llm.assert_not_called()
        rows = self.led.rows("SELECT * FROM tasks WHERE id = ?", (tid,))
        self.assertEqual(rows[0]["status"], "done")  # left for the next tick, not rejected
        events = self.led.rows("SELECT action FROM events WHERE entity = ?", (f"task:{tid}",))
        self.assertEqual([e["action"] for e in events], ["budget_exhausted"])


if __name__ == "__main__":
    unittest.main()
