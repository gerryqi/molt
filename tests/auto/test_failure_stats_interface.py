import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from molt.world import World


class TestFailureStatsInterface(unittest.TestCase):
    def setUp(self):
        self.w = World(Path("/tmp"))

    def test_empty_stats(self):
        """Empty stats: get_failure_stats returns empty dict, query specific class returns 0."""
        self.assertEqual(self.w.get_failure_stats(), {})
        self.assertEqual(self.w.get_failure_stats("nonexistent"), 0)

    def test_single_class_count(self):
        """After record_failure(task_id, class), get_failure_stats(class) >= 1."""
        self.w.record_failure("task-001", "tests_failed")
        count = self.w.get_failure_stats("tests_failed")
        self.assertGreaterEqual(count, 1)
        self.assertEqual(count, 1)

    def test_multi_class_count(self):
        """Multiple classes tracked independently; full dict shows all."""
        self.w.record_failure("task-001", "tests_failed")
        self.w.record_failure("task-002", "tests_failed")
        self.w.record_failure("task-003", "review_rejected")
        stats = self.w.get_failure_stats()
        self.assertEqual(stats["tests_failed"], 2)
        self.assertEqual(stats["review_rejected"], 1)

    def test_legacy_class_count_pattern(self):
        """Old pattern record_failure(class, count_int) still works."""
        self.w.record_failure("a", 3)
        self.w.record_failure("b", 2)
        self.assertEqual(self.w.get_failure_stats("a"), 3)
        self.assertEqual(self.w.get_failure_stats("b"), 2)


if __name__ == "__main__":
    unittest.main()
