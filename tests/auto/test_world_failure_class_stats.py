"""Tests for World.get_failure_class_stats()."""
import unittest
from pathlib import Path
from src.molt.world import World


class TestGetFailureClassStats(unittest.TestCase):
    def setUp(self):
        self.w = World(Path("/tmp/test_world_fc"))

    def test_empty_tasks_returns_empty_dict(self):
        self.assertEqual(self.w.get_failure_class_stats(), {})

    def test_groups_by_failure_class(self):
        self.w.add_task({"id": "1", "failure_class": "review_rejected"})
        self.w.add_task({"id": "2", "failure_class": "review_rejected"})
        self.w.add_task({"id": "3", "failure_class": "timeout"})
        self.w.add_task({"id": "4", "failure_class": "review_rejected"})
        self.w.add_task({"id": "5", "failure_class": "timeout"})
        result = self.w.get_failure_class_stats()
        self.assertEqual(result, {"review_rejected": 3, "timeout": 2})

    def test_tasks_without_failure_class_ignored(self):
        self.w.add_task({"id": "1"})
        self.w.add_task({"id": "2", "failure_class": ""})
        self.w.add_task({"id": "3", "failure_class": "rules_rejected"})
        result = self.w.get_failure_class_stats()
        self.assertEqual(result, {"rules_rejected": 1})

    def test_returns_new_dict_not_reference(self):
        self.w.add_task({"id": "1", "failure_class": "timeout"})
        r1 = self.w.get_failure_class_stats()
        r1["timeout"] = 999
        r2 = self.w.get_failure_class_stats()
        self.assertEqual(r2["timeout"], 1)


if __name__ == "__main__":
    unittest.main()
