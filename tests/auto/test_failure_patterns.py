"""Tests for src/molt/failure_patterns.py module."""

import unittest

from molt.failure_patterns import FAILURE_SIGNATURES, match_failure_class


class TestFailureSignatures(unittest.TestCase):

    def test_signatures_list_not_empty(self):
        self.assertGreaterEqual(len(FAILURE_SIGNATURES), 1)

    def test_has_tests_failed_signature(self):
        classes = [s["failure_class"] for s in FAILURE_SIGNATURES]
        self.assertIn("tests_failed", classes)

    def test_each_signature_has_required_keys(self):
        for sig in FAILURE_SIGNATURES:
            self.assertIn("failure_class", sig)
            self.assertIn("trigger_description", sig)
            self.assertIn("check_fn", sig)
            self.assertTrue(callable(sig["check_fn"]))


class TestMatchFailureClass(unittest.TestCase):

    def test_known_tests_failed_by_failure_class_field(self):
        task = {"failure_class": "tests_failed"}
        self.assertEqual(match_failure_class(task), "tests_failed")

    def test_known_tests_failed_by_message(self):
        task = {"message": "test failure detected in suite"}
        self.assertEqual(match_failure_class(task), "tests_failed")

    def test_known_tests_failed_by_flag(self):
        task = {"tests_failed": True}
        self.assertEqual(match_failure_class(task), "tests_failed")

    def test_known_path_violation(self):
        task = {"failure_class": "path_violation"}
        self.assertEqual(match_failure_class(task), "path_violation")

    def test_known_gate_skip(self):
        task = {"failure_class": "gate_skip"}
        self.assertEqual(match_failure_class(task), "gate_skip")

    def test_unknown_returns_none(self):
        task = {"message": "everything went fine", "status": "success"}
        self.assertIsNone(match_failure_class(task))

    def test_empty_task_returns_none(self):
        self.assertIsNone(match_failure_class({}))


if __name__ == "__main__":
    unittest.main()
