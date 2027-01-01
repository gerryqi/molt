"""F-020 behavior proof gate: added auto tests must fail on the base commit and pass on head."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from molt import proof_gate

NAME_STATUS = (
    "M\tsrc/molt/scout.py\n"
    "A\ttests/auto/test_new_behaviour.py\n"
    "A\ttests/test_other.py\n"
    "A\ttests/auto/helper.py\n"
    "D\ttests/auto/test_gone.py\n"
)


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr or proc.stdout)
    return proc.stdout


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class AddedTestFilesTest(unittest.TestCase):
    def test_only_added_auto_tests_are_selected(self):
        self.assertEqual(proof_gate.added_test_files(NAME_STATUS), ["tests/auto/test_new_behaviour.py"])

    def test_prefix_is_configurable_for_nova_profiles(self):
        status = "A\ttests/test_nova_behaviour.py\nA\ttests/auto/test_ignored.py\n"
        self.assertEqual(proof_gate.added_test_files(status, prefix="tests"), ["tests/test_nova_behaviour.py"])

    def test_garbage_and_plain_diffs_are_ignored(self):
        self.assertEqual(proof_gate.added_test_files(""), [])
        plain = "--- a/tests/auto/test_x.py\n+++ b/tests/auto/test_x.py\n"
        self.assertEqual(proof_gate.added_test_files(plain), [])


class SummarizeTest(unittest.TestCase):
    FILES = ["tests/auto/test_a.py"]

    def test_head_pass_base_fail_is_ok(self):
        out = proof_gate.summarize({"tests/auto/test_a.py": True}, {"tests/auto/test_a.py": False}, self.FILES)
        self.assertTrue(out["ok"])
        self.assertEqual(out["reason"], "")

    def test_base_pass_is_weak_proof(self):
        out = proof_gate.summarize({"tests/auto/test_a.py": True}, {"tests/auto/test_a.py": True}, self.FILES)
        self.assertFalse(out["ok"])
        self.assertIn("already passes on base", out["reason"])
        self.assertEqual(out["weak"], self.FILES)

    def test_head_failure_wins(self):
        out = proof_gate.summarize({"tests/auto/test_a.py": False}, {"tests/auto/test_a.py": False}, self.FILES)
        self.assertFalse(out["ok"])
        self.assertIn("does not pass on head", out["reason"])
        self.assertEqual(out["broken"], self.FILES)


class EvaluateTest(unittest.TestCase):
    """Real temp git repos: one where the test depends on the change, one where it does not."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="molt-proof-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        _git(self.repo, "init", "-q")
        _git(self.repo, "config", "user.email", "t@example.com")
        _git(self.repo, "config", "user.name", "t")
        _write(self.repo / "src" / "pkg" / "__init__.py", "")
        _write(self.repo / "src" / "pkg" / "mod.py", "def value():\n    return 1\n")
        _write(
            self.repo / "tests" / "auto" / "test_existing.py",
            "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n",
        )
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "base")
        self.base = _git(self.repo, "rev-parse", "HEAD").strip()

    def _commit(self, message: str) -> None:
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", message)

    def test_test_that_depends_on_the_change_passes_the_gate(self):
        _write(self.repo / "src" / "pkg" / "mod.py", "def value():\n    return 2\n")
        _write(
            self.repo / "tests" / "auto" / "test_mod.py",
            "import unittest\nfrom pkg.mod import value\n\n\n"
            "class T(unittest.TestCase):\n    def test_value(self):\n        self.assertEqual(value(), 2)\n",
        )
        self._commit("change value to 2")
        report = proof_gate.evaluate(self.repo, self.repo, self.base, ["tests/auto/test_mod.py"])
        self.assertTrue(report["ok"], report)
        self.assertTrue(report["head"]["tests/auto/test_mod.py"])
        self.assertFalse(report["base"]["tests/auto/test_mod.py"])
        self.assertEqual(report["skipped"], "")
        self.assertFalse((self.tmp / "proof-base-repo").exists())

    def test_test_that_passes_on_base_is_rejected_as_weak_proof(self):
        _write(self.repo / "src" / "pkg" / "mod.py", "def value():\n    return 2\n")
        _write(
            self.repo / "tests" / "auto" / "test_mod.py",
            "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_trivial(self):\n        self.assertTrue(True)\n",
        )
        self._commit("no-op test")
        report = proof_gate.evaluate(self.repo, self.repo, self.base, ["tests/auto/test_mod.py"])
        self.assertFalse(report["ok"])
        self.assertIn("already passes on base", report["reason"])

    def test_bad_base_sha_skips_instead_of_blocking(self):
        _write(
            self.repo / "tests" / "auto" / "test_mod.py",
            "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n",
        )
        self._commit("add trivially passing test")
        report = proof_gate.evaluate(self.repo, self.repo, "not-a-sha", ["tests/auto/test_mod.py"])
        self.assertTrue(report["ok"])
        self.assertTrue(report["skipped"])

    def test_missing_test_file_on_head_is_broken(self):
        report = proof_gate.evaluate(self.repo, self.repo, self.base, ["tests/auto/test_missing.py"])
        self.assertFalse(report["ok"])
        self.assertEqual(report["broken"], ["tests/auto/test_missing.py"])


if __name__ == "__main__":
    unittest.main()
