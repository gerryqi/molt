import unittest
from pathlib import Path
from src.molt.world import World


class TestFailurePatternKnowledge(unittest.TestCase):
    def setUp(self):
        self.w = World(Path("/tmp/test_world_fp"))

    def test_record_and_lookup_match(self):
        self.w.record_failure_pattern(
            "p1", "timeout on large files", ["timeout", "large"]
        )
        self.w.record_failure_pattern(
            "p2", "import cycle detected", ["import", "cycle"]
        )
        results = self.w.lookup_failure_patterns("the process hit a timeout on large input")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["pattern_id"], "p1")

    def test_lookup_no_match(self):
        self.w.record_failure_pattern(
            "p1", "timeout on large files", ["timeout", "large"]
        )
        results = self.w.lookup_failure_patterns("everything worked fine")
        self.assertEqual(results, [])

    def test_lookup_case_insensitive(self):
        self.w.record_failure_pattern(
            "p1", "Timeout issue", ["TIMEOUT"]
        )
        results = self.w.lookup_failure_patterns("got a timeout error")
        self.assertEqual(len(results), 1)

    def test_multiple_patterns_match(self):
        self.w.record_failure_pattern("p1", "a", ["alpha"])
        self.w.record_failure_pattern("p2", "b", ["beta"])
        self.w.record_failure_pattern("p3", "c", ["gamma"])
        results = self.w.lookup_failure_patterns("alpha and beta both triggered")
        ids = [r["pattern_id"] for r in results]
        self.assertIn("p1", ids)
        self.assertIn("p2", ids)
        self.assertNotIn("p3", ids)


if __name__ == "__main__":
    unittest.main()