"""Tests for src/molt/guard.py failure-mode rule engine."""

import unittest

from molt.guard import FAILURE_RULES, check_plan


class TestGuard(unittest.TestCase):
    def test_failure_rules_not_empty(self):
        self.assertGreaterEqual(len(FAILURE_RULES), 1)

    def test_failure_rules_have_missing_test_pattern(self):
        names = [r["name"] for r in FAILURE_RULES]
        self.assertIn("missing_test_file", names)

    def test_check_plan_returns_true_for_missing_test(self):
        task = {"files": ["src/molt/scout.py", "src/molt/planner.py"]}
        self.assertTrue(check_plan(task))

    def test_check_plan_returns_false_for_normal_task(self):
        task = {"files": ["src/molt/scout.py", "tests/auto/test_scout.py"]}
        self.assertFalse(check_plan(task))

    def test_check_plan_returns_false_for_test_only_task(self):
        task = {"files": ["tests/auto/test_guard.py"]}
        self.assertFalse(check_plan(task))

    def test_check_plan_returns_false_for_empty(self):
        task = {}
        self.assertFalse(check_plan(task))


if __name__ == "__main__":
    unittest.main()
