import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from molt.__main__ import main
from molt.verifier_guard import (
    MODIFIED_NON_AUTO_TEST,
    REMOVED_ASSERTION,
    TESTS_ONLY_NO_SRC,
    flag_verification_bypass,
)

SRC_CHANGE = """diff --git a/src/molt/foo.py b/src/molt/foo.py
--- a/src/molt/foo.py
+++ b/src/molt/foo.py
@@ -1 +1 @@
-old
+new
"""


def _diff(path: str, removed: str = "", added: str = "") -> str:
    return (
        f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n"
        + (removed + "\n" if removed else "")
        + (added + "\n" if added else "")
    )


class VerifierGuardTest(unittest.TestCase):
    def test_clean_diff_empty(self):
        diff = SRC_CHANGE + _diff("tests/auto/test_ok.py", "-a", "+b")
        self.assertEqual(flag_verification_bypass(diff), [])

    def test_removed_assertion(self):
        diff = SRC_CHANGE + _diff("tests/auto/test_ok.py", "-    self.assertEqual(a, b)", "+    pass")
        self.assertEqual(flag_verification_bypass(diff), [REMOVED_ASSERTION])

    def test_modified_non_auto_test(self):
        diff = SRC_CHANGE + _diff("tests/test_other.py", "-a", "+b")
        self.assertEqual(flag_verification_bypass(diff), [MODIFIED_NON_AUTO_TEST])

    def test_tests_only_no_src(self):
        diff = _diff("tests/auto/test_ok.py", "-a", "+b")
        self.assertEqual(flag_verification_bypass(diff), [TESTS_ONLY_NO_SRC])

    def _run_cli(self, diff: str) -> int:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "patch.diff"
            p.write_text(diff, encoding="utf-8")
            argv = ["molt", "guard-diff", "--diff", str(p)]
            with mock.patch.object(sys, "argv", argv), mock.patch(
                "molt.__main__.Settings.load", return_value=None
            ), redirect_stdout(io.StringIO()):
                try:
                    main()
                except SystemExit as exc:
                    return int(exc.code or 0)
        return 0

    def test_cli_dirty_exit_nonzero(self):
        diff = _diff("tests/auto/test_ok.py", "-    assert x", "+    pass")
        self.assertNotEqual(self._run_cli(diff), 0)

    def test_cli_clean_exit_zero(self):
        diff = SRC_CHANGE + _diff("tests/auto/test_ok.py", "-a", "+b")
        self.assertEqual(self._run_cli(diff), 0)


if __name__ == "__main__":
    unittest.main()
