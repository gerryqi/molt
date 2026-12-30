"""Tests for deploy_guard module."""

import unittest

from molt.deploy_guard import DEPLOY_FAILURE_PATTERNS, get_deploy_checklist


class TestDeployGuard(unittest.TestCase):
    def test_patterns_non_empty(self):
        self.assertGreaterEqual(len(DEPLOY_FAILURE_PATTERNS), 2)

    def test_each_entry_has_required_fields(self):
        required = {"id", "description", "check_method"}
        for entry in DEPLOY_FAILURE_PATTERNS:
            self.assertTrue(required.issubset(entry.keys()), f"Missing fields in {entry}")

    def test_get_deploy_checklist_returns_list(self):
        result = get_deploy_checklist()
        self.assertIsInstance(result, list)
        self.assertGreater(len(result), 0)

    def test_length_consistency(self):
        self.assertEqual(len(get_deploy_checklist()), len(DEPLOY_FAILURE_PATTERNS))

    def test_known_patterns_present(self):
        ids = {e["id"] for e in DEPLOY_FAILURE_PATTERNS}
        self.assertIn("race_condition", ids)
        self.assertIn("env_drift", ids)


if __name__ == "__main__":
    unittest.main()
