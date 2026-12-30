"""Tests for baseline regression guard."""

import tempfile
import unittest
from pathlib import Path

from molt import regression

CASE = '''import unittest

class Sample(unittest.TestCase):
    def test_pass(self):
        self.assertEqual(1, 1)

    def test_fail(self):
        self.assertEqual(1, 2)
'''


class RegressionTest(unittest.TestCase):
    def test_run_suite_returns_keys_and_booleans(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "tests").mkdir()
            (root / "tests" / "test_sample.py").write_text(CASE, encoding="utf-8")
            (root / "src").mkdir()
            res = regression.run_suite(root, timeout=30)
            self.assertTrue(isinstance(res, dict))
            pass_keys = [k for k in res if "test_pass" in k]
            fail_keys = [k for k in res if "test_fail" in k]
            self.assertTrue(pass_keys, res)
            self.assertTrue(fail_keys, res)
            self.assertTrue(res[pass_keys[0]])
            self.assertFalse(res[fail_keys[0]])

    def test_guard_no_regression_when_all_pass(self):
        base = {"a.test_one": True, "a.test_two": True}
        cand = {"a.test_one": True, "a.test_two": True}
        out = regression.regression_guard(base, cand)
        self.assertFalse(out["regressed"])
        self.assertEqual(out["failed"], [])

    def test_guard_regression_lists_failed_test(self):
        base = {"a.test_one": True, "a.test_two": True}
        cand = {"a.test_one": True, "a.test_two": False}
        out = regression.regression_guard(base, cand)
        self.assertTrue(out["regressed"])
        self.assertIn("a.test_two", out["failed"])

    def test_guard_missing_candidate_counts_as_regression(self):
        base = {"a.test_one": True}
        cand = {}
        out = regression.regression_guard(base, cand)
        self.assertTrue(out["regressed"])
        self.assertIn("a.test_one", out["failed"])

    def test_guard_baseline_failure_or_new_not_regression(self):
        base = {"a.test_old_fail": False}
        cand = {"a.test_old_fail": True, "a.test_new": True}
        out = regression.regression_guard(base, cand)
        self.assertFalse(out["regressed"])
        self.assertEqual(out["failed"], [])


if __name__ == "__main__":
    unittest.main()
