"""Daily token budget: derived from llm_trace, 0 = unlimited, gates scout/steward/artisan."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from molt import budget, runtime_settings, steward, summary
from molt.config import Settings
from molt.ledger import Ledger, utcnow


class TokenBudgetTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="molt-tok-"))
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

    def _spend(self, tokens: int) -> None:
        self.led.conn.execute(
            "INSERT INTO llm_trace(ts, role, task_id, purpose, model, tokens) VALUES (?, ?, ?, ?, ?, ?)",
            (utcnow(), "artisan", None, "candidate_diff", "m", tokens),
        )
        self.led.conn.commit()

    def test_default_cap_and_zero_means_unlimited(self):
        self.assertEqual(runtime_settings.BY_KEY["llm.daily_token_budget"]["default"], 1_500_000)
        self.assertEqual(budget.token_cap(self.settings, self.led), 1_500_000)
        runtime_settings.update_settings(self.led, {"llm.daily_token_budget": 0}, "admin")
        self.assertEqual(budget.token_cap(self.settings, self.led), 0)
        self._spend(5_000_000)
        self.assertFalse(budget.tokens_exhausted(self.settings, self.led))  # 0 = unlimited

    def test_tokens_exhausted_from_trace_sum(self):
        runtime_settings.update_settings(self.led, {"llm.daily_token_budget": 100}, "admin")
        self._spend(40)
        self.assertEqual(budget.tokens_used_today(self.led), 40)
        self.assertFalse(budget.tokens_exhausted(self.settings, self.led))
        self._spend(70)
        self.assertEqual(budget.tokens_used_today(self.led), 110)
        self.assertTrue(budget.tokens_exhausted(self.settings, self.led))

    def test_steward_and_summary_see_the_token_budget(self):
        runtime_settings.update_settings(self.led, {"llm.daily_token_budget": 50}, "admin")
        self._spend(60)
        self.assertFalse(steward.consume_daily(self.settings, self.led))
        payload = summary.collect_summary(self.settings)
        self.assertEqual(payload["budget"]["llm"]["tokens_used"], 60)
        self.assertEqual(payload["budget"]["llm"]["tokens_cap"], 50)


if __name__ == "__main__":
    unittest.main()
