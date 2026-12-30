"""Tests for needs_reverification boundary detection."""

import unittest

from molt.planner import needs_reverification


class TestNeedsReverification(unittest.TestCase):
    def test_boundary_true(self):
        # 5/6 ≈ 0.833, threshold 0.8 → [0.65, 0.95] → True
        self.assertTrue(needs_reverification([True]*5 + [False], threshold=0.8))

    def test_clear_pass_false(self):
        # 10/10 = 1.0, not in [0.65, 0.95] → False
        self.assertFalse(needs_reverification([True]*10, threshold=0.8))

    def test_clear_fail_false(self):
        # 1/10 = 0.1, not in [0.65, 0.95] → False
        self.assertFalse(needs_reverification([True] + [False]*9, threshold=0.8))

    def test_empty_returns_false(self):
        self.assertFalse(needs_reverification([], threshold=0.8))

    def test_upper_boundary_inclusive(self):
        # pass_rate exactly 0.95 → True
        results = [True]*19 + [False]*1  # 19/20 = 0.95
        self.assertTrue(needs_reverification(results, threshold=0.8))

    def test_lower_boundary_inclusive(self):
        # pass_rate exactly 0.65 → True
        results = [True]*13 + [False]*7  # 13/20 = 0.65
        self.assertTrue(needs_reverification(results, threshold=0.8))


if __name__ == "__main__":
    unittest.main()