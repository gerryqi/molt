"""steward._merge_candidate_branch: fast-forward, and regular merge when the base moved ahead."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from molt import steward


def git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)


class MergeCandidateBranchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="molt-merge-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        git(self.tmp, "init", "-q", "-b", "main")
        git(self.tmp, "config", "user.email", "t@example.com")
        git(self.tmp, "config", "user.name", "t")
        (self.tmp / "a.txt").write_text("a\n", encoding="utf-8")
        git(self.tmp, "add", "-A")
        git(self.tmp, "commit", "-q", "-m", "base")

    def test_fast_forward(self):
        git(self.tmp, "checkout", "-q", "-b", "cand")
        (self.tmp / "b.txt").write_text("b\n", encoding="utf-8")
        git(self.tmp, "add", "-A")
        git(self.tmp, "commit", "-q", "-m", "cand")
        git(self.tmp, "checkout", "-q", "main")
        steward._merge_candidate_branch(self.tmp, "cand")
        self.assertTrue((self.tmp / "b.txt").exists())

    def test_diverged_base_falls_back_to_regular_merge(self):
        git(self.tmp, "checkout", "-q", "-b", "cand")
        (self.tmp / "b.txt").write_text("b\n", encoding="utf-8")
        git(self.tmp, "add", "-A")
        git(self.tmp, "commit", "-q", "-m", "cand")
        git(self.tmp, "checkout", "-q", "main")
        (self.tmp / "c.txt").write_text("c\n", encoding="utf-8")
        git(self.tmp, "add", "-A")
        git(self.tmp, "commit", "-q", "-m", "manual")
        steward._merge_candidate_branch(self.tmp, "cand")
        self.assertTrue((self.tmp / "b.txt").exists())
        self.assertTrue((self.tmp / "c.txt").exists())

    def test_conflict_raises_and_leaves_repo_clean(self):
        git(self.tmp, "checkout", "-q", "-b", "cand")
        (self.tmp / "a.txt").write_text("candidate\n", encoding="utf-8")
        git(self.tmp, "add", "-A")
        git(self.tmp, "commit", "-q", "-m", "cand")
        git(self.tmp, "checkout", "-q", "main")
        (self.tmp / "a.txt").write_text("manual\n", encoding="utf-8")
        git(self.tmp, "add", "-A")
        git(self.tmp, "commit", "-q", "-m", "manual")
        with self.assertRaises(RuntimeError):
            steward._merge_candidate_branch(self.tmp, "cand")
        self.assertEqual((self.tmp / "a.txt").read_text(encoding="utf-8"), "manual\n")
        self.assertFalse((self.tmp / ".git" / "MERGE_HEAD").exists())


class BaselineForCandidateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="molt-base-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        git(self.tmp, "init", "-q", "-b", "main")
        git(self.tmp, "config", "user.email", "t@example.com")
        git(self.tmp, "config", "user.name", "t")
        (self.tmp / "tests").mkdir()
        (self.tmp / "tests" / "test_a.py").write_text("", encoding="utf-8")
        git(self.tmp, "add", "-A")
        git(self.tmp, "commit", "-q", "-m", "base")
        git(self.tmp, "checkout", "-q", "-b", "cand")
        (self.tmp / "tests" / "test_new_by_cand.py").write_text("", encoding="utf-8")
        git(self.tmp, "add", "-A")
        git(self.tmp, "commit", "-q", "-m", "cand")
        git(self.tmp, "checkout", "-q", "main")
        (self.tmp / "tests" / "test_b.py").write_text("", encoding="utf-8")
        git(self.tmp, "add", "-A")
        git(self.tmp, "commit", "-q", "-m", "base moved")

    def test_tests_added_on_base_after_fork_are_ignored(self):
        baseline = {"test_a.T.t1": True, "test_b.T.t2": True, "test_new_by_cand.T.t3": True}
        kept = steward._baseline_for_candidate(self.tmp, "cand", baseline)
        self.assertEqual(set(kept), {"test_a.T.t1", "test_new_by_cand.T.t3"})  # only base-added module dropped


if __name__ == "__main__":
    unittest.main()
