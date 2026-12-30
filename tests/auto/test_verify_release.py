"""Tests for verify_release pre-deploy check."""

import unittest

from molt.release_verify import verify_release


class TestVerifyRelease(unittest.TestCase):

    def test_no_match_returns_pass(self):
        patterns = [
            {"pattern_name": "race_condition", "match_conditions": {"concurrent_writes": True}},
        ]
        context = {"concurrent_writes": False, "env": "prod"}
        ok, reasons = verify_release(patterns, context)
        self.assertTrue(ok)
        self.assertEqual(reasons, [])

    def test_single_match_returns_fail(self):
        patterns = [
            {"pattern_name": "race_condition", "match_conditions": {"concurrent_writes": True}},
        ]
        context = {"concurrent_writes": True, "env": "prod"}
        ok, reasons = verify_release(patterns, context)
        self.assertFalse(ok)
        self.assertEqual(len(reasons), 1)
        self.assertIn("race_condition", reasons[0])

    def test_multiple_matches_returns_all_reasons(self):
        patterns = [
            {"pattern_name": "race_condition", "match_conditions": {"concurrent_writes": True}},
            {"pattern_name": "env_dependency", "match_conditions": {"env": "staging"}},
        ]
        context = {"concurrent_writes": True, "env": "staging"}
        ok, reasons = verify_release(patterns, context)
        self.assertFalse(ok)
        self.assertEqual(len(reasons), 2)

    def test_empty_patterns_returns_pass(self):
        ok, reasons = verify_release([], {"any": "context"})
        self.assertTrue(ok)
        self.assertEqual(reasons, [])

    def test_partial_conditions_match_all_required(self):
        patterns = [
            {"pattern_name": "combo", "match_conditions": {"a": 1, "b": 2}},
        ]
        context = {"a": 1, "b": 99}
        ok, _ = verify_release(patterns, context)
        self.assertTrue(ok)

    def test_list_membership_condition(self):
        patterns = [
            {"pattern_name": "bad_env", "match_conditions": {"env": ["dev", "staging"]}},
        ]
        context = {"env": "dev"}
        ok, reasons = verify_release(patterns, context)
        self.assertFalse(ok)

    def test_name_fallback_when_no_conditions(self):
        patterns = [
            {"pattern_name": "anchor_health"},
        ]
        context = {"status": "anchor_health issue detected"}
        ok, reasons = verify_release(patterns, context)
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
