"""Tests for World.record_failure and World.get_failure_stats (dict API)."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from molt.world import World


class TestWorldFailureStats(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.w = World(Path(self._tmp.name))

    def tearDown(self):
        self._tmp.cleanup()

    def test_record_failure_default_count(self):
        self.w.record_failure("gate_blocked")
        stats = self.w.get_failure_stats()
        self.assertEqual(stats, {"gate_blocked": 1})

    def test_record_failure_cumulative(self):
        self.w.record_failure("tests_failed", 2)
        self.w.record_failure("tests_failed", 3)
        stats = self.w.get_failure_stats()
        self.assertEqual(stats["tests_failed"], 5)

    def test_get_failure_stats_returns_dict(self):
        self.w.record_failure("a", 1)
        self.w.record_failure("b", 2)
        stats = self.w.get_failure_stats()
        self.assertIsInstance(stats, dict)
        self.assertEqual(stats, {"a": 1, "b": 2})

    def test_get_failure_stats_with_class_name_returns_int(self):
        self.w.record_failure("x", 4)
        self.assertEqual(self.w.get_failure_stats("x"), 4)
        self.assertEqual(self.w.get_failure_stats("y"), 0)

    def test_empty_stats(self):
        self.assertEqual(self.w.get_failure_stats(), {})


if __name__ == "__main__":
    unittest.main()
