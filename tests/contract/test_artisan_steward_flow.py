"""Contract: artisan.process_task -> steward.review_task -> merge/deploy in a temp git repo."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from molt import artisan, regression, steward
from molt.ledger import Ledger
from molt.llm import LLMError

from .fakes import FakeLLMClient, git, init_temp_repo, make_settings

DEMO_MODULE = '"""Contract demo module."""\n\n\ndef greet() -> str:\n    return "hi"\n'
DEMO_TEST = (
    "import unittest\n\n"
    "from molt.contract_demo import greet\n\n\n"
    "class ContractDemoTest(unittest.TestCase):\n"
    "    def test_greet(self):\n"
    '        self.assertEqual(greet(), "hi")\n'
)
ARTISAN_REPLY = {
    "reflection": "add contract_demo module with greet and an auto test",
    "new_files": {
        "src/molt/contract_demo.py": DEMO_MODULE,
        "tests/auto/test_contract_demo.py": DEMO_TEST,
    },
}
BAD_EDIT_REPLY = {
    "reflection": "try to edit a frozen kernel file",
    "edits": [
        {
            "path": "src/molt/steward.py",
            "find": "MAX_TASK_ATTEMPTS = 2",
            "replace": "MAX_TASK_ATTEMPTS = 99",
        }
    ],
}


class _FlowCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="molt-contract-flow-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = init_temp_repo(self.tmp / "repo")
        self.settings = make_settings(self.repo)
        self.led = Ledger(self.settings.ledger_path)
        self.addCleanup(self.led.close)
        self.req = self._add_requirement()
        self.task_id = self.led.add_task(
            self.req["id"], "add contract demo module", "create the module and a test", status="leased"
        )

    def _add_requirement(self) -> dict:
        md = Path(self.led.path).parent / "REQ-CONTRACT-1.md"
        md.write_text("# REQ-CONTRACT-1\n", encoding="utf-8")
        self.led.add_requirement(
            {
                "req_id": "REQ-CONTRACT-1",
                "title": "add contract demo module",
                "source": "manual",
                "source_url": "",
                "priority": "high",
                "status": "building",
                "md_path": str(md),
                "motivation": "contract test",
                "acceptance": [
                    "new module src/molt/contract_demo.py exposes greet() returning hi",
                    "an auto test covers greet",
                ],
                "change_points": [
                    "new file src/molt/contract_demo.py",
                    "new file tests/auto/test_contract_demo.py",
                ],
                "node_id": "F-002",
            }
        )
        return self.led.rows("SELECT * FROM requirements WHERE req_id = ?", ("REQ-CONTRACT-1",))[0]

    def _task(self) -> dict:
        return dict(self.led.rows("SELECT * FROM tasks WHERE id = ?", (self.task_id,))[0])

    def _run_artisan(self, replies: list) -> dict:
        client = FakeLLMClient(replies)
        return artisan.process_task(
            self.settings, self.repo, self.led, self._task(), client, lambda _m: None
        )

    def _artifacts(self) -> tuple[str, str]:
        art_dir = self.settings.state_dir / "artifacts" / f"task-{self.task_id}"
        diff_text = (art_dir / "diff.patch").read_text(encoding="utf-8")
        tests_log = (art_dir / "tests.log").read_text(encoding="utf-8")
        return diff_text, tests_log

    def _review_reply(self, items: list[dict], satisfied: bool = True) -> dict:
        return {"satisfied": satisfied, "summary": "contract review", "items": items}

    def _seed_baseline(self, results: dict[str, bool]) -> None:
        self.led.set_meta("active_version", "vCONTRACT-BASE")
        path = steward._baseline_file(self.settings, "vCONTRACT-BASE")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(results), encoding="utf-8")


class ArtisanContractTest(_FlowCase):
    def test_commit_message_is_english_and_lists_paths(self):
        msg = artisan.build_commit_message(
            {"req_id": "REQ-X", "title": "中文标题"},
            {"id": 7, "title": "中文任务"},
            ["src/molt/x.py", "tests/auto/test_x.py"],
        )
        self.assertEqual(msg, "artisan: REQ-X task 7 - update src/molt/x.py, tests/auto/test_x.py")
        self.assertTrue(msg.isascii())

    def test_artisan_applies_edits_commits_branch_and_saves_artifacts(self):
        outcome = self._run_artisan([ARTISAN_REPLY])
        self.assertEqual(outcome["status"], "done")
        self.assertEqual(outcome["files"], ["src/molt/contract_demo.py", "tests/auto/test_contract_demo.py"])
        task = self._task()
        self.assertEqual(task["status"], "done")
        worktree = self.repo / "state" / "worktrees" / f"task-{self.task_id}"
        self.assertTrue((worktree / "src" / "molt" / "contract_demo.py").is_file())
        subject = git(worktree, "log", "-1", "--format=%s")
        self.assertIn("artisan: REQ-CONTRACT-1", subject)
        self.assertTrue(subject.isascii())
        diff_text, tests_log = self._artifacts()
        self.assertIn("def greet()", diff_text)
        self.assertIn("--- tests_auto ---", tests_log)
        actions = [row["action"] for row in self.led.rows("SELECT action FROM events ORDER BY id")]
        self.assertIn("task_done", actions)
        self.assertTrue(self.led.verify_audit())

    def test_budget_exhausted_requeues_without_counting_attempt(self):
        from molt.budget import daily_budget as _daily

        settings0 = make_settings(self.repo, budget_max=1)
        _daily(settings0.state_dir, 1).consume(1)
        client = FakeLLMClient([])
        outcome = artisan.process_task(
            settings0, self.repo, self.led, self._task(), client, lambda _m: None
        )
        self.assertEqual(outcome["status"], "budget_exhausted")
        self.assertEqual(client.calls, [])
        task = self._task()
        self.assertEqual(task["status"], "queued")
        self.assertEqual(task["attempts"], 0)
        self.assertFalse((self.repo / "state" / "worktrees" / f"task-{self.task_id}").exists())
        events = self.led.rows("SELECT action, details_json FROM events ORDER BY id")
        budget_events = [row for row in events if row["action"] == "budget_exhausted"]
        self.assertEqual(len(budget_events), 1)
        self.assertEqual(json.loads(budget_events[0]["details_json"])["failure_class"], "budget_exhausted")

    def test_llm_error_then_success_on_second_attempt(self):
        outcome = self._run_artisan([LLMError("model output is not valid JSON"), ARTISAN_REPLY])
        self.assertEqual(outcome["status"], "done")
        self.assertEqual(self._task()["status"], "done")
        self.assertIn("artisan: REQ-CONTRACT-1", git(self.repo / "state" / "worktrees" / f"task-{self.task_id}", "log", "-1", "--format=%s"))

    def test_rule_rejected_edit_retries_then_fails(self):
        outcome = self._run_artisan([BAD_EDIT_REPLY, BAD_EDIT_REPLY])
        self.assertEqual(outcome["status"], "failed")
        task = self._task()
        self.assertEqual(task["status"], "failed")
        self.assertEqual(task["failure_class"], "rules_rejected")
        self.assertIn("frozen", task["result_summary"])
        self.assertFalse((self.repo / "state" / "worktrees" / f"task-{self.task_id}").exists())
        failure = self.settings.state_dir / "artifacts" / f"task-{self.task_id}" / "failure.txt"
        self.assertTrue(failure.is_file())
        actions = [row["action"] for row in self.led.rows("SELECT action FROM events ORDER BY id")]
        self.assertIn("task_failed", actions)


class StewardContractTest(_FlowCase):
    def _run_review(self, replies: list) -> dict:
        client = FakeLLMClient(replies)
        task = self._task()
        return steward.review_task(self.settings, self.repo, self.led, task, client, lambda _m: None)

    def test_steward_reviews_merges_tags_and_requests_deploy(self):
        self.assertEqual(self._run_artisan([ARTISAN_REPLY])["status"], "done")
        diff_text, tests_log = self._artifacts()
        self.assertIn("def greet()", diff_text)
        self.assertIn("--- tests_auto ---", tests_log)
        worktree = self.repo / "state" / "worktrees" / f"task-{self.task_id}"
        self._seed_baseline(regression.run_suite(worktree))
        verdict = self._review_reply(
            [
                {"id": "E1", "artifact": "diff.patch", "quote": "def greet()"},
                {"id": "E2", "artifact": "tests.log", "quote": "--- tests_auto ---"},
            ]
        )
        outcome = self._run_review([verdict])
        self.assertEqual(outcome["status"], "merged")
        tag = outcome["tag"]
        self.assertTrue(tag.startswith("v-REQ-CONTRACT-1-t"))
        task = self._task()
        self.assertEqual(task["status"], "merged")
        self.assertEqual(self.led.get_meta("pending_version", ""), tag)
        self.assertEqual(self.led.get_meta("pending_req", ""), "REQ-CONTRACT-1")
        self.assertTrue((self.repo / "src" / "molt" / "contract_demo.py").is_file())
        self.assertTrue((self.settings.state_dir / "versions" / tag / "src" / "molt" / "contract_demo.py").is_file())
        self.assertEqual(git(self.repo, "tag", "--list", tag), tag)
        self.assertEqual(
            self.led.rows("SELECT status FROM requirements WHERE req_id = 'REQ-CONTRACT-1'")[0]["status"],
            "deployed",
        )
        actions = [row["action"] for row in self.led.rows("SELECT action FROM events ORDER BY id")]
        self.assertIn("deploy_requested", actions)
        self.assertFalse(worktree.exists())
        self.assertTrue(self.led.verify_audit())

    def test_steward_rejects_fabricated_evidence_and_retries_with_brief(self):
        self.assertEqual(self._run_artisan([ARTISAN_REPLY])["status"], "done")
        verdict = self._review_reply(
            [{"id": "E1", "artifact": "tests.log", "quote": "THIS QUOTE IS FABRICATED 12345"}]
        )
        brief = {"brief": "cite real evidence lines from tests.log"}
        outcome = self._run_review([verdict, brief])
        self.assertEqual(outcome["status"], "rejected")
        self.assertIn("E1", outcome["reason"])
        task = self._task()
        self.assertEqual(task["status"], "rejected")
        self.assertEqual(task["failure_class"], "review_rejected")
        rejected = self.led.rows("SELECT details_json FROM events WHERE action = 'task_rejected'")[-1]
        details = json.loads(rejected["details_json"])
        self.assertEqual(details["evidence_unverified"], ["E1"])
        self.assertEqual(details["failure_class"], "review_rejected")
        retry = self.led.rows(
            "SELECT id, status FROM tasks WHERE requirement_id = ? AND id != ? ORDER BY id",
            (self.req["id"], self.task_id),
        )
        self.assertEqual(len(retry), 1)
        self.assertEqual(retry[0]["status"], "queued")
        self.assertEqual(self.led.get_meta("pending_version", ""), "")

    def test_steward_rejects_when_worktree_tests_fail(self):
        self.assertEqual(self._run_artisan([ARTISAN_REPLY])["status"], "done")
        worktree = self.repo / "state" / "worktrees" / f"task-{self.task_id}"
        (worktree / "tests" / "auto" / "test_contract_demo.py").write_text(
            "import unittest\n\n\nclass BrokenTest(unittest.TestCase):\n"
            "    def test_broken(self):\n        self.assertTrue(False)\n",
            encoding="utf-8",
        )
        verdict = self._review_reply([])
        outcome = self._run_review([verdict, {"brief": "fix the failing test"}])
        self.assertEqual(outcome["status"], "rejected")
        self.assertEqual(outcome["reason"], "tests failed")
        task = self._task()
        self.assertEqual(task["status"], "rejected")
        self.assertEqual(task["failure_class"], "tests_failed")

    def test_steward_blocks_requirement_after_attempts_exhausted_missing_worktree(self):
        self.led.add_task(self.req["id"], "old rejected attempt", "x", status="rejected")
        missing_id = self.led.add_task(self.req["id"], "missing worktree task", "y", status="done")
        self.led.update_task(missing_id, worktree=str(self.repo / "state" / "worktrees" / "task-missing"))
        task = dict(self.led.rows("SELECT * FROM tasks WHERE id = ?", (missing_id,))[0])
        client = FakeLLMClient([{"satisfied": False, "summary": "cannot verify", "items": []}])
        outcome = steward.review_task(self.settings, self.repo, self.led, task, client, lambda _m: None)
        self.assertEqual(outcome["status"], "rejected")
        self.assertIn("tests failed", outcome["reason"])
        self.assertEqual(
            self.led.rows("SELECT status FROM requirements WHERE req_id = 'REQ-CONTRACT-1'")[0]["status"],
            "blocked",
        )
        actions = [row["action"] for row in self.led.rows("SELECT action FROM events ORDER BY id")]
        self.assertIn("requirement_blocked", actions)

    def test_steward_regression_gate_rejects_candidate_missing_baseline_test(self):
        self.assertEqual(self._run_artisan([ARTISAN_REPLY])["status"], "done")
        worktree = self.repo / "state" / "worktrees" / f"task-{self.task_id}"
        baseline = dict(regression.run_suite(worktree))
        baseline["test_removed.TestGone.test_deleted"] = True
        self._seed_baseline(baseline)
        verdict = self._review_reply(
            [
                {"id": "E1", "artifact": "diff.patch", "quote": "def greet()"},
                {"id": "E2", "artifact": "tests.log", "quote": "--- tests_auto ---"},
            ]
        )
        brief = {"brief": "restore the baseline test that disappeared"}
        outcome = self._run_review([verdict, brief])
        self.assertEqual(outcome["status"], "rejected")
        self.assertIn("回归守卫拒绝", outcome["reason"])
        self.assertIn("test_removed.TestGone.test_deleted", outcome["reason"])
        rejected = self.led.rows("SELECT details_json FROM events WHERE action = 'task_rejected'")[-1]
        details = json.loads(rejected["details_json"])
        self.assertIn("test_removed.TestGone.test_deleted", details["regression_failed"])
        self.assertEqual(details["failure_class"], "review_rejected")
        self.assertEqual(self.led.get_meta("pending_version", ""), "")
        task = self._task()
        self.assertEqual(task["status"], "rejected")
        self.assertEqual(task["failure_class"], "review_rejected")


if __name__ == "__main__":
    unittest.main()
