"""F-020/F-021 wiring: proof gate and second opinion gate the merge inside steward.review_task."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from molt import runtime_settings, steward
from molt.config import Settings
from molt.ledger import Ledger

TEST_OUTPUT = "OK ran 3 tests\n"
SRC_DIFF = "--- a/src/molt/planner.py\n+++ b/src/molt/planner.py\n@@ -1 +1,2 @@\n x = 1\n+y = 2\n"


def make_settings(tmp: Path) -> Settings:
    state_dir = tmp / "state"
    (state_dir / "worktrees").mkdir(parents=True, exist_ok=True)
    (tmp / "requirements").mkdir(parents=True, exist_ok=True)
    return Settings(
        repo_root=tmp,
        state_dir=state_dir,
        ledger_path=str(state_dir / "ledger.sqlite"),
        requirements_dir=tmp / "requirements",
        llm_budget_max=60,
    )


class _Case(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="molt-gates-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.settings = make_settings(self.tmp)
        self.led = Ledger(self.settings.ledger_path)
        self.addCleanup(self.led.close)

    def setup_task(self) -> dict:
        md = self.tmp / "requirements" / "REQ-GATE-1.md"
        md.write_text("# REQ-GATE-1\n", encoding="utf-8")
        self.led.add_requirement(
            {
                "req_id": "REQ-GATE-1",
                "title": "gate wiring",
                "source": "manual",
                "source_url": "",
                "priority": "high",
                "status": "proposed",
                "md_path": str(md),
                "motivation": "t",
                "acceptance": ["a1"],
            }
        )
        req = self.led.rows("SELECT * FROM requirements WHERE req_id = ?", ("REQ-GATE-1",))[0]
        task_id = self.led.add_task(req["id"], "task title", "do it", status="done")
        art = self.settings.state_dir / "artifacts" / f"task-{task_id}"
        art.mkdir(parents=True, exist_ok=True)
        (art / "diff.patch").write_text(SRC_DIFF, encoding="utf-8")
        (art / "tests.log").write_text(TEST_OUTPUT, encoding="utf-8")
        self.led.add_artifact(task_id, "diff", str(art / "diff.patch"), "", "")
        self.led.add_artifact(task_id, "tests", str(art / "tests.log"), "", "")
        worktree = self.settings.state_dir / "worktrees" / f"task-{task_id}"
        worktree.mkdir(parents=True, exist_ok=True)
        row = dict(self.led.rows("SELECT * FROM tasks WHERE id = ?", (task_id,))[0])
        return dict(row, worktree=str(worktree), branch=f"auto/task-{task_id}")

    def review(self, task: dict, *, proof=None, second=None, web=None):
        ok_verdict = {
            "satisfied": True,
            "summary": "satisfied",
            "items": [{"id": "E1", "artifact": "tests.log", "quote": "OK ran 3 tests"}],
        }
        patchers = [
            mock.patch.object(
                steward.sandbox, "run_checks", return_value={"ok": True, "output": TEST_OUTPUT, "step": "tests"}
            ),
            mock.patch.object(steward.sandbox, "git", return_value=SimpleNamespace(stdout=SRC_DIFF)),
            mock.patch.object(steward.sandbox, "git_ok", return_value="abc1234"),
            mock.patch.object(steward.sandbox, "snapshot_src"),
            mock.patch.object(steward.sandbox, "remove_worktree"),
            mock.patch.object(steward.sandbox, "set_activity"),
            mock.patch.object(steward, "review_with_llm", return_value=ok_verdict),
            mock.patch.object(steward, "create_task_for_requirement"),
            mock.patch.object(steward, "consume_daily", return_value=True),
            mock.patch.object(steward, "proof_gate"),
            mock.patch.object(steward, "reviewers"),
            mock.patch.object(steward, "web_gate"),
        ]
        for patcher in patchers:
            self.addCleanup(patcher.stop)
        mocks = [patcher.start() for patcher in patchers]
        proof_mod, reviewers_mod, web_mod = mocks[9], mocks[10], mocks[11]
        web_mod.check.return_value = web
        proof_mod.check.return_value = proof
        reviewers_mod.second_opinion.return_value = second or {
            "available": True,
            "satisfied": True,
            "summary": "ok",
            "concerns": [],
        }
        llm = mocks[6]
        logs: list[str] = []
        outcome = steward.review_task(self.settings, self.settings.repo_root, self.led, task, client=None, log=logs.append)
        return outcome, logs, {"llm": llm, "proof": proof_mod, "reviewers": reviewers_mod, "web": web_mod, "create": mocks[7]}


class ProofGateWiringTest(_Case):
    def test_weak_proof_rejects_before_the_llm_review(self):
        task = self.setup_task()
        report = {
            "ok": False,
            "reason": "proof test already passes on base: tests/auto/test_x.py",
            "weak": ["tests/auto/test_x.py"],
            "broken": [],
            "skipped": "",
        }
        outcome, _logs, mocks = self.review(task, proof=report)
        self.assertEqual(outcome["status"], "rejected")
        self.assertIn("证明门", outcome["reason"])
        mocks["llm"].assert_not_called()
        event = self.led.rows("SELECT details_json FROM events WHERE action = 'task_rejected'")[-1]
        self.assertIn("证明门", event["details_json"])
        row = self.led.rows("SELECT failure_class FROM tasks WHERE id = ?", (task["id"],))[0]
        self.assertEqual(row["failure_class"], "gate_rejected")

    def test_no_added_test_means_no_gate_and_merge_proceeds(self):
        task = self.setup_task()
        outcome, _logs, mocks = self.review(task, proof=None)
        self.assertEqual(outcome["status"], "merged")
        mocks["llm"].assert_called_once()


class SecondOpinionWiringTest(_Case):
    def test_disagreeing_second_opinion_rejects_after_first_approval(self):
        task = self.setup_task()
        second = {"available": True, "satisfied": False, "summary": "测试断言弱化", "concerns": ["断言被弱化"]}
        outcome, _logs, mocks = self.review(task, proof=None, second=second)
        self.assertEqual(outcome["status"], "rejected")
        self.assertIn("第二意见", outcome["reason"])
        mocks["llm"].assert_called_once()
        actions = [row["action"] for row in self.led.rows("SELECT action FROM events")]
        self.assertIn("second_opinion", actions)
        row = self.led.rows("SELECT failure_class FROM tasks WHERE id = ?", (task["id"],))[0]
        self.assertEqual(row["failure_class"], "gate_rejected")

    def test_unavailable_second_opinion_does_not_block(self):
        task = self.setup_task()
        second = {"available": False, "satisfied": False, "summary": "second opinion unavailable", "concerns": []}
        outcome, _logs, _mocks = self.review(task, proof=None, second=second)
        self.assertEqual(outcome["status"], "merged")

    def test_second_opinion_switch_off_skips_the_call(self):
        runtime_settings.update_settings(self.led, {"review.second_opinion": False}, "admin")
        task = self.setup_task()
        outcome, _logs, mocks = self.review(task, proof=None)
        self.assertEqual(outcome["status"], "merged")
        mocks["reviewers"].second_opinion.assert_not_called()


class WebGateWiringTest(_Case):
    def test_web_gate_failure_rejects_before_the_llm_review(self):
        task = self.setup_task()
        report = {"ok": False, "reason": "web static gate: cjk=['web/src/components/CostView.tsx: 费用']", "built_out": ""}
        outcome, _logs, mocks = self.review(task, proof=None, web=report)
        self.assertEqual(outcome["status"], "rejected")
        self.assertIn("Web 门拒绝", outcome["reason"])
        mocks["llm"].assert_not_called()
        row = self.led.rows("SELECT failure_class FROM tasks WHERE id = ?", (task["id"],))[0]
        self.assertEqual(row["failure_class"], "gate_rejected")

    def test_built_out_is_published_into_web_out_after_merge(self):
        task = self.setup_task()
        built = self.tmp / "built-out"
        built.mkdir(parents=True, exist_ok=True)
        (built / "index.html").write_text("<html>console</html>", encoding="utf-8")
        report = {"ok": True, "reason": "", "built_out": str(built)}
        outcome, _logs, _mocks = self.review(task, proof=None, web=report)
        self.assertEqual(outcome["status"], "merged")
        self.assertTrue((self.tmp / "web" / "out" / "index.html").is_file())
        actions = [row["action"] for row in self.led.rows("SELECT action FROM events")]
        self.assertIn("web_out_published", actions)


if __name__ == "__main__":
    unittest.main()
