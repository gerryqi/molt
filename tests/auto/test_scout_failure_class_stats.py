"""Tests for scout.get_failure_class_stats (REQ-20261230-0010-1-s3)."""

import unittest

from molt.scout import get_failure_class_stats


class TestGetFailureClassStats(unittest.TestCase):
    def test_basic_aggregation(self):
        tasks = [
            {"id": 1, "failure_class": "review_rejected"},
            {"id": 2, "failure_class": "review_rejected"},
            {"id": 3, "failure_class": "build_failed"},
        ]
        result = get_failure_class_stats(tasks)
        self.assertEqual(result, {"review_rejected": 2, "build_failed": 1})

    def test_empty_list(self):
        self.assertEqual(get_failure_class_stats([]), {})

    def test_missing_failure_class_skipped(self):
        tasks = [
            {"id": 1},
            {"id": 2, "failure_class": ""},
            {"id": 3, "failure_class": None},
            {"id": 4, "failure_class": "timeout"},
        ]
        result = get_failure_class_stats(tasks)
        self.assertEqual(result, {"timeout": 1})

    def test_review_rejected_trending_to_zero(self):
        """Simulate pre_gate_check deployed: review_rejected drops to 0."""
        before = [
            {"failure_class": "review_rejected"},
            {"failure_class": "review_rejected"},
            {"failure_class": "review_rejected"},
            {"failure_class": "build_failed"},
        ]
        after = [
            {"failure_class": "build_failed"},
            {"failure_class": "build_failed"},
        ]
        stats_before = get_failure_class_stats(before)
        stats_after = get_failure_class_stats(after)
        self.assertEqual(stats_before.get("review_rejected", 0), 3)
        self.assertEqual(stats_after.get("review_rejected", 0), 0)

    def test_single_category(self):
        tasks = [{"failure_class": "review_rejected"}]
        self.assertEqual(get_failure_class_stats(tasks), {"review_rejected": 1})


if __name__ == "__main__":
    unittest.main()
