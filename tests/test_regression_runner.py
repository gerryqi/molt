"""regression.run_suite: structured results (pass/fail/skip) immune to noisy test stdout."""
from __future__ import annotations

import shutil
import tempfile
import textwrap
import unittest
from pathlib import Path

from molt import regression


class RegressionRunnerTest(unittest.TestCase):
    def test_results_survive_noisy_output_and_mark_skips_absent(self):
        tmp = Path(tempfile.mkdtemp(prefix="molt-reg-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tmp / "tests").mkdir()
        (tmp / "tests" / "test_sample.py").write_text(
            textwrap.dedent(
                """
                import sys, unittest

                class T(unittest.TestCase):
                    def test_ok(self):
                        sys.stdout.write("noise without newline")  # would swallow a -v result line
                        self.assertTrue(True)

                    def test_bad(self):
                        self.assertEqual(1, 2)

                    @unittest.skip("skip me")
                    def test_skip(self):
                        pass
                """
            ),
            encoding="utf-8",
        )
        res = regression.run_suite(tmp, timeout=60)
        self.assertIs(res.get("test_sample.T.test_ok"), True)
        self.assertIs(res.get("test_sample.T.test_bad"), False)
        self.assertNotIn("test_sample.T.test_skip", res)

    def test_guard_flags_only_explicit_failures_of_passing_baseline(self):
        base = {"a": True, "b": True, "c": False}
        cand = {"a": True, "b": False, "c": True}
        out = regression.regression_guard(base, cand)
        self.assertTrue(out["regressed"])
        self.assertEqual(out["failed"], ["b"])


if __name__ == "__main__":
    unittest.main()
