"""Tests for src/molt/review_gate.py check_task."""

import unittest

from molt.review_gate import COVERAGE_THRESHOLD, check_task


class TestCheckTask(unittest.TestCase):

    def test_reject_low_coverage(self):
        task = {"acceptance_coverage": 0.5, "expected_gain": 1.0}
        passed, reason = check_task(task)
        self.assertFalse(passed)
        self.assertIn("acceptance_coverage", reason)

    def test_reject_zero_gain(self):
        task = {"acceptance_coverage": 0.9, "expected_gain": 0.0}
        passed, reason = check_task(task)
        self.assertFalse(passed)
        self.assertIn("expected_gain", reason)

    def test_reject_negative_gain(self):
        task = {"acceptance_coverage": 1.0, "expected_gain": -2.0}
        passed, reason = check_task(task)
        self.assertFalse(passed)
        self.assertIn("expected_gain", reason)

    def test_pass_normal(self):
        task = {"acceptance_coverage": 0.95, "expected_gain": 3.0}
        passed, reason = check_task(task)
        self.assertTrue(passed)
        self.assertEqual(reason, "ok")

    def test_pass_missing_fields(self):
        task = {"title": "something"}
        passed, reason = check_task(task)
        self.assertTrue(passed)
        self.assertEqual(reason, "ok")

    def test_threshold_boundary(self):
        task = {"acceptance_coverage": COVERAGE_THRESHOLD, "expected_gain": 0.1}
        passed, _ = check_task(task)
        self.assertTrue(passed)


if __name__ == "__main__":
    unittest.main()
