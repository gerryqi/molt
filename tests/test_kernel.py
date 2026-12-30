"""Offline tests for the kernel pieces: Ledger tasks/leases, sandbox diff rules, Steward picking."""

import tempfile
import unittest
from pathlib import Path

from molt import sandbox, steward
from molt.ledger import Ledger


class TestLedgerTasks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.led = Ledger(str(Path(self.tmp.name) / "ledger.sqlite"))

    def tearDown(self):
        self.led.close()
        self.tmp.cleanup()

    def test_task_queue_lease_and_release(self):
        req_id = self.led.add_requirement(
            {"req_id": "REQ-1", "title": "T", "acceptance": ["a", "b"], "priority": "high"}
        )
        task_id = self.led.add_task(req_id, "T", "do it")
        claimed = self.led.claim_next_queued_task("artisan-1", lease_seconds=600)
        self.assertEqual(claimed["id"], task_id)
        self.assertEqual(claimed["status"], "leased")
        self.assertEqual(claimed["attempts"], 1)
        self.assertIsNone(self.led.claim_next_queued_task("artisan-2"))
        # expire the lease manually
        self.led.update_task(task_id, lease_expires_at="2000-01-01T00:00:00+00:00")
        released = self.led.release_expired_leases()
        self.assertEqual(released, [task_id])
        row = self.led.list_tasks(status="queued")[0]
        self.assertEqual(row["assignee"], "")
        self.assertEqual(row["attempts"], 1)

    def test_review_queue_and_artifacts(self):
        req_id = self.led.add_requirement({"req_id": "REQ-2", "title": "T2", "acceptance": ["x"]})
        task_id = self.led.add_task(req_id, "T2", "i")
        self.assertIsNotNone(self.led.open_task_for_requirement(req_id))
        self.led.update_task(task_id, status="done", result_summary="ok")
        self.assertEqual(len(self.led.list_tasks(status="done")), 1)
        self.led.add_artifact(task_id, "diff", "/tmp/x", "abc", "s")
        self.assertEqual(len(self.led.artifacts_for_task(task_id)), 1)

    def test_steward_pick_order_prefers_fewer_acceptance(self):
        self.led.add_requirement({"req_id": "R-h4", "title": "four", "acceptance": ["a", "b", "c", "d"], "priority": "high"})
        self.led.add_requirement({"req_id": "R-h2", "title": "two", "acceptance": ["a", "b"], "priority": "high"})
        self.led.add_requirement({"req_id": "R-m1", "title": "medium", "acceptance": ["a"], "priority": "medium"})
        picked = steward.pick_next_requirement(self.led)
        self.assertEqual(picked["req_id"], "R-h2")


class TestSandboxRules(unittest.TestCase):
    def setUp(self):
        import subprocess

        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "repo"
        (self.repo / "src" / "molt").mkdir(parents=True)
        (self.repo / "tests" / "auto").mkdir(parents=True)
        (self.repo / "src" / "molt" / "scout.py").write_text("def value():\n    return 1\n", encoding="utf-8")
        (self.repo / "tests" / "test_base.py").write_text("import unittest\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.repo), "init", "-b", "main"], capture_output=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.name", "T"], capture_output=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.email", "t@e.com"], capture_output=True)
        subprocess.run(["git", "-C", str(self.repo), "add", "-A"], capture_output=True)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-m", "base"], capture_output=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_allowed_edit_and_new_test_file(self):
        payload = {
            "edits": [{"path": "src/molt/scout.py", "find": "return 1", "replace": "return 2"}],
            "new_files": {"tests/auto/test_auto.py": "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n"},
        }
        info = sandbox.apply_candidate(self.repo, payload)
        self.assertEqual(sorted(info["files"]), ["src/molt/scout.py", "tests/auto/test_auto.py"])
        self.assertEqual((self.repo / "src" / "molt" / "scout.py").read_text(encoding="utf-8"), "def value():\n    return 2\n")

    def test_frozen_path_and_forbidden_content_rejected(self):
        with self.assertRaises(sandbox.RuleError):
            sandbox.apply_candidate(self.repo, {"edits": [{"path": "tests/test_base.py", "find": "import unittest", "replace": "x"}]})
        with self.assertRaises(sandbox.RuleError):
            sandbox.apply_candidate(
                self.repo,
                {"edits": [{"path": "src/molt/scout.py", "find": "return 1", "replace": "import subprocess\n    return 1"}]},
            )
        with self.assertRaises(sandbox.RuleError):
            sandbox.apply_candidate(self.repo, {"edits": [{"path": "src/molt/ledger.py", "find": "x", "replace": "y"}]})
        self.assertEqual((self.repo / "src" / "molt" / "scout.py").read_text(encoding="utf-8"), "def value():\n    return 1\n")

    def test_find_must_match_once(self):
        with self.assertRaises(sandbox.RuleError):
            sandbox.apply_candidate(self.repo, {"edits": [{"path": "src/molt/scout.py", "find": "missing", "replace": "x"}]})


if __name__ == "__main__":
    unittest.main()
