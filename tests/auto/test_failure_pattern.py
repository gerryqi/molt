import unittest
from pathlib import Path
from molt.world import World


class TestFailurePattern(unittest.TestCase):

    def setUp(self):
        self.world = World(Path("/tmp/test_fp"))

    def test_add_and_query(self):
        self.world.add_failure_pattern(
            "review_rejected", "desc_ctx_mismatch", ["clarify_context", "add_preconditions"]
        )
        results = self.world.query_failure_patterns("review_rejected")
        self.assertIsInstance(results, list)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["failure_class"], "review_rejected")
        self.assertEqual(results[0]["pattern_signature"], "desc_ctx_mismatch")
        self.assertIn("clarify_context", results[0]["countermeasures"])

    def test_query_filters_by_class(self):
        self.world.add_failure_pattern("review_rejected", "sig1", ["cm1"])
        self.world.add_failure_pattern("deploy_failed", "sig2", ["cm2"])
        rr = self.world.query_failure_patterns("review_rejected")
        self.assertEqual(len(rr), 1)
        self.assertEqual(rr[0]["pattern_signature"], "sig1")
        df = self.world.query_failure_patterns("deploy_failed")
        self.assertEqual(len(df), 1)
        self.assertEqual(df[0]["pattern_signature"], "sig2")

    def test_query_empty_class(self):
        self.world.add_failure_pattern("review_rejected", "x", ["y"])
        results = self.world.query_failure_patterns("nonexistent")
        self.assertEqual(results, [])

    def test_multiple_entries_same_class(self):
        self.world.add_failure_pattern("review_rejected", "sig_a", ["fix_a"])
        self.world.add_failure_pattern("review_rejected", "sig_b", ["fix_b"])
        results = self.world.query_failure_patterns("review_rejected")
        self.assertEqual(len(results), 2)

    def test_add_returns_entry_dict(self):
        entry = self.world.add_failure_pattern("test_class", "sig", ["c1", "c2"])
        self.assertIsInstance(entry, dict)
        self.assertEqual(entry["failure_class"], "test_class")
        self.assertEqual(entry["countermeasures"], ["c1", "c2"])


if __name__ == "__main__":
    unittest.main()
