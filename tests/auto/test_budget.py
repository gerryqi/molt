import tempfile
import unittest
from pathlib import Path
from unittest import mock

from molt import planner
from molt.budget import LlmBudget


class FakeLedger:
    def __init__(self):
        self.audits = []

    def audit(self, *args, **kwargs):
        self.audits.append((args, kwargs))


class TestLlmBudget(unittest.TestCase):
    def test_consume_until_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            budget = LlmBudget(max_calls=2, state_dir=Path(tmp))
            self.assertEqual(budget.remaining(), 2)
            self.assertTrue(budget.consume())
            self.assertEqual(budget.remaining(), 1)
            self.assertTrue(budget.consume())
            self.assertEqual(budget.remaining(), 0)
            self.assertFalse(budget.consume())
            self.assertEqual(budget.calls, 2)
            self.assertFalse(budget.consume())
            self.assertEqual(budget.calls, 2)

    def test_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = LlmBudget(max_calls=1, state_dir=Path(tmp))
            self.assertTrue(first.consume())
            second = LlmBudget(max_calls=1, state_dir=Path(tmp))
            self.assertEqual(second.remaining(), 0)
            self.assertFalse(second.consume())
            self.assertEqual(second.calls, 1)

    def test_zero_budget_means_unlimited(self):
        with tempfile.TemporaryDirectory() as tmp:
            budget = LlmBudget(max_calls=0, state_dir=Path(tmp))
            self.assertTrue(budget.unlimited)
            self.assertIsNone(budget.remaining())
            self.assertFalse(budget.exhausted)
            for _ in range(3):
                self.assertTrue(budget.consume())
            self.assertEqual(budget.calls, 3)

    def test_exhausted_budget_stops_at_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            budget = LlmBudget(max_calls=1, state_dir=Path(tmp))
            self.assertTrue(budget.consume())
            self.assertTrue(budget.exhausted)
            self.assertEqual(budget.remaining(), 0)
            self.assertFalse(budget.consume())


class TestPlannerBudget(unittest.TestCase):
    def test_skip_llm_when_exhausted(self):
        with tempfile.TemporaryDirectory() as tmp:
            budget = LlmBudget(max_calls=1, state_dir=Path(tmp))
            self.assertTrue(budget.consume())
            client = mock.Mock()
            client.complete_json.side_effect = AssertionError("complete_json must not be called")
            ledger = FakeLedger()
            items = [{"url": "https://example/x", "source": "arxiv", "title": "t", "summary": "s"}]
            result = planner.generate_requirements(items, client, budget=budget, ledger=ledger)
            self.assertEqual(result, [])
            client.complete_json.assert_not_called()
            events = [args[1] for args, _ in ledger.audits]
            self.assertIn("budget_exhausted", events)

    def test_exhausted_after_one_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            budget = LlmBudget(max_calls=1, state_dir=Path(tmp))
            client = mock.Mock()
            client.complete_json.return_value = {"requirements": []}
            ledger = FakeLedger()
            items = [{"url": "https://example/x", "source": "arxiv", "title": "t", "summary": "s"}]
            planner.generate_requirements(items, client, budget=budget, ledger=ledger)
            self.assertEqual(client.complete_json.call_count, 1)
            client.complete_json.side_effect = AssertionError("complete_json must not be called")
            result = planner.generate_requirements(items, client, budget=budget, ledger=ledger)
            self.assertEqual(result, [])
            self.assertEqual(client.complete_json.call_count, 1)
            events = [args[1] for args, _ in ledger.audits]
            self.assertIn("budget_exhausted", events)


if __name__ == "__main__":
    unittest.main()
