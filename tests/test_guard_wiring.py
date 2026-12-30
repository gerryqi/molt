"""P2 kernel wiring tests for W-02 (diff guard), W-03 (sampled recheck), W-07 (regression guard)."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from molt import anchor, regression, steward
from molt.config import Settings
from molt.ledger import Ledger

TEST_OUTPUT = "OK ran 3 tests\n"
SRC_DIFF = """--- a/src/molt/planner.py
+++ b/src/molt/planner.py
@@ -1 +1,2 @@
 x = 1
+y = 2
"""
SRC_AND_TEST_DIFF = SRC_DIFF + """--- a/tests/auto/test_new.py
+++ b/tests/auto/test_new.py
@@ -1 +1,2 @@
+self.assertTrue(True)
"""
REMOVED_ASSERT_DIFF = """--- a/tests/auto/test_demo.py
+++ b/tests/auto/test_demo.py
@@ -1,2 +1 @@
 def test_demo():
-    self.assertEqual(1, 1)
"""
NON_AUTO_TEST_DIFF = """--- a/tests/test_api.py
+++ b/tests/test_api.py
@@ -1 +1,2 @@
 x = 1
+y = 2
"""
TESTS_ONLY_DIFF = """--- a/tests/auto/test_demo.py
+++ b/tests/auto/test_demo.py
@@ -1 +1,2 @@
+self.assertTrue(True)
"""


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


def add_requirement(led: Ledger, req_id: str = "REQ-GUARD-1") -> dict:
    md = Path(led.path).parent / f"{req_id}.md"
    md.write_text(f"# {req_id}\n", encoding="utf-8")
    led.add_requirement(
        {
            "req_id": req_id,
            "title": "guard wiring requirement",
            "source": "manual",
            "source_url": "",
            "priority": "high",
            "status": "proposed",
            "md_path": str(md),
            "motivation": "test",
            "acceptance": ["a1"],
        }
    )
    return led.rows("SELECT * FROM requirements WHERE req_id = ?", (req_id,))[0]


class _GuardCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="molt-guard-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.settings = make_settings(self.tmp)

    def open_ledger(self) -> Ledger:
        led = Ledger(self.settings.ledger_path)
        self.addCleanup(led.close)
        return led

    def _setup_task(self, led: Ledger) -> dict:
        req = add_requirement(led)
        task_id = led.add_task(req["id"], "task title", "do the thing", status="done")
        art_dir = self.settings.state_dir / "artifacts" / f"task-{task_id}"
        art_dir.mkdir(parents=True, exist_ok=True)
        diff = art_dir / "diff.patch"
        diff.write_text(SRC_DIFF, encoding="utf-8")
        tests = art_dir / "tests.log"
        tests.write_text(TEST_OUTPUT, encoding="utf-8")
        led.add_artifact(task_id, "diff", str(diff), "", "")
        led.add_artifact(task_id, "tests", str(tests), "", "")
        task = dict(led.rows("SELECT * FROM tasks WHERE id = ?", (task_id,))[0])
        worktree = self.settings.state_dir / "worktrees" / f"task-{task_id}"
        worktree.mkdir(parents=True, exist_ok=True)
        return dict(task, worktree=str(worktree), branch=f"auto/task-{task_id}")

    def _review(self, led: Ledger, task: dict, *, diff_text: str, verdict: dict, runner=None):
        checks = {"ok": True, "output": TEST_OUTPUT, "step": "tests"}
        run_checks = mock.patch.object(steward.sandbox, "run_checks", return_value=checks)
        git_patch = mock.patch.object(steward.sandbox, "git")
        git_ok_patch = mock.patch.object(steward.sandbox, "git_ok")
        snapshot = mock.patch.object(steward.sandbox, "snapshot_src")
        remove_tree = mock.patch.object(steward.sandbox, "remove_worktree")
        activity = mock.patch.object(steward.sandbox, "set_activity")
        llm_patch = mock.patch.object(steward, "review_with_llm", return_value=verdict)
        create_patch = mock.patch.object(steward, "create_task_for_requirement")
        run_checks.start()
        snapshot.start()
        remove_tree.start()
        activity.start()
        git_mock = git_patch.start()
        git_ok = git_ok_patch.start()
        llm_mock = llm_patch.start()
        create_task = create_patch.start()
        for started in (run_checks, git_patch, git_ok_patch, snapshot, remove_tree, activity, llm_patch, create_patch):
            self.addCleanup(started.stop)
        git_mock.return_value = SimpleNamespace(stdout=diff_text)
        git_ok.return_value = "abc1234"
        runner_patch = None
        if runner is not None:
            runner_patch = mock.patch.object(steward, "_worktree_test_runner", return_value=runner)
            runner_patch.start()
            self.addCleanup(runner_patch.stop)
        logs: list[str] = []
        outcome = steward.review_task(
            self.settings, self.settings.repo_root, led, task, client=None, log=logs.append
        )
        return outcome, logs, llm_mock, create_task, git_ok


class DiffGuardWiringTest(_GuardCase):
    """W-02: verification-bypass diffs are rejected before the LLM review."""

    def test_three_flags_reject_without_llm_review(self):
        cases = [
            (REMOVED_ASSERT_DIFF, "removed_assertion"),
            (NON_AUTO_TEST_DIFF, "modified_non_auto_test"),
            (TESTS_ONLY_DIFF, "tests_only_no_src"),
        ]
        for diff_text, marker in cases:
            with self.subTest(marker=marker):
                settings = make_settings(self.tmp / marker)
                self.settings = settings
                (settings.state_dir / "worktrees").mkdir(parents=True, exist_ok=True)
                led = self.open_ledger()
                task = self._setup_task(led)
                verdict = {"satisfied": True, "summary": "ok", "items": []}
                outcome, _logs, llm_mock, create_task, _git_ok = self._review(
                    led, task, diff_text=diff_text, verdict=verdict
                )
                self.assertEqual(outcome["status"], "rejected")
                self.assertIn(marker, outcome["reason"])
                llm_mock.assert_not_called()
                create_task.assert_called_once()
                task_row = led.rows("SELECT status FROM tasks WHERE id = ?", (task["id"],))[0]
                self.assertEqual(task_row["status"], "rejected")
                rejected = led.rows("SELECT details_json FROM events WHERE action = 'task_rejected'")[-1]
                details = json.loads(rejected["details_json"])
                self.assertIn(marker, details.get("guard_markers", []))

    def test_compliant_diff_enters_llm_review_and_merges(self):
        led = self.open_ledger()
        task = self._setup_task(led)
        verdict = {
            "satisfied": True,
            "summary": "satisfied",
            "items": [{"id": "E1", "artifact": "tests.log", "quote": "OK ran 3 tests"}],
        }
        outcome, _logs, llm_mock, _create_task, _git_ok = self._review(
            led, task, diff_text=SRC_DIFF, verdict=verdict
        )
        llm_mock.assert_called_once()
        self.assertEqual(outcome["status"], "merged")
        self.assertTrue(led.get_meta("pending_version"))


class RecheckWiringTest(_GuardCase):
    """W-03: sampled test rerun in the worktree gates the merge."""

    def _passing_verdict(self) -> dict:
        return {
            "satisfied": True,
            "summary": "satisfied",
            "items": [{"id": "E1", "artifact": "tests.log", "quote": "OK ran 3 tests"}],
        }

    def test_recheck_failure_rejects_before_merge(self):
        led = self.open_ledger()
        task = self._setup_task(led)
        runner = lambda _name: (False, "FAIL: assertion failed")  # noqa: E731
        outcome, logs, _llm, create_task, git_ok = self._review(
            led, task, diff_text=SRC_AND_TEST_DIFF, verdict=self._passing_verdict(), runner=runner
        )
        self.assertEqual(outcome["status"], "rejected")
        self.assertIn("抽查重跑失败", outcome["reason"])
        self.assertIn("tests/auto/test_new.py", outcome["reason"])
        create_task.assert_called_once()
        merge_calls = [call for call in git_ok.call_args_list if call.args[1:2] == ("merge",)]
        self.assertEqual(merge_calls, [])
        rejected = led.rows("SELECT details_json FROM events WHERE action = 'task_rejected'")[-1]
        details = json.loads(rejected["details_json"])
        self.assertTrue(details["recheck"]["rechecked"])
        self.assertFalse(details["recheck"]["results"][0]["ok"])
        self.assertTrue(any("recheck failed" in line for line in logs))

    def test_recheck_success_merges(self):
        led = self.open_ledger()
        task = self._setup_task(led)
        runner = lambda _name: (True, "OK")  # noqa: E731
        outcome, _logs, _llm, _create_task, git_ok = self._review(
            led, task, diff_text=SRC_AND_TEST_DIFF, verdict=self._passing_verdict(), runner=runner
        )
        self.assertEqual(outcome["status"], "merged")
        merge_calls = [call for call in git_ok.call_args_list if call.args[1:2] == ("merge",)]
        self.assertEqual(len(merge_calls), 1)
        self.assertTrue(led.get_meta("pending_version"))


class RegressionGuardWiringTest(_GuardCase):
    """W-07: baseline-passed tests failing in the candidate reject the merge."""

    def _passing_verdict(self) -> dict:
        return {
            "satisfied": True,
            "summary": "satisfied",
            "items": [{"id": "E1", "artifact": "tests.log", "quote": "OK ran 3 tests"}],
        }

    def _seed_baseline(self, led: Ledger, results: dict[str, bool]) -> None:
        led.set_meta("active_version", "vBASE")
        path = self.settings.state_dir / "baselines" / "vBASE.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(results), encoding="utf-8")

    def test_candidate_regression_rejects_with_test_names(self):
        led = self.open_ledger()
        self._seed_baseline(led, {"tests.test_x.T.test_ok": True})
        task = self._setup_task(led)
        with mock.patch.object(regression, "run_suite", return_value={"tests.test_x.T.test_ok": False}):
            outcome, logs, _llm, create_task, _git_ok = self._review(
                led, task, diff_text=SRC_DIFF, verdict=self._passing_verdict()
            )
        self.assertEqual(outcome["status"], "rejected")
        self.assertIn("回归守卫拒绝", outcome["reason"])
        self.assertIn("tests.test_x.T.test_ok", outcome["reason"])
        create_task.assert_called_once()
        rejected = led.rows("SELECT details_json FROM events WHERE action = 'task_rejected'")[-1]
        details = json.loads(rejected["details_json"])
        self.assertEqual(details["regression_failed"], ["tests.test_x.T.test_ok"])
        self.assertTrue(any("regression guard rejected" in line for line in logs))

    def test_candidate_without_regression_merges(self):
        led = self.open_ledger()
        self._seed_baseline(led, {"tests.test_x.T.test_ok": True})
        task = self._setup_task(led)
        with mock.patch.object(
            regression,
            "run_suite",
            return_value={"tests.test_x.T.test_ok": True, "tests.auto.test_new.T.test_new": True},
        ):
            outcome, _logs, _llm, _create_task, _git_ok = self._review(
                led, task, diff_text=SRC_DIFF, verdict=self._passing_verdict()
            )
        self.assertEqual(outcome["status"], "merged")
        self.assertTrue(led.get_meta("pending_version"))

    def test_ensure_baseline_suite_caches_active_results(self):
        led = self.open_ledger()
        led.set_meta("active_version", "vCACHE")
        fake_src = self.settings.state_dir / "versions" / "vCACHE" / "src"
        (fake_src / "molt").mkdir(parents=True, exist_ok=True)
        with mock.patch.object(steward.sandbox, "version_src", return_value=fake_src), mock.patch.object(
            regression, "run_suite", return_value={"t.one": True}
        ) as suite:
            first = steward._ensure_baseline_suite(self.settings, self.settings.repo_root, led, lambda _m: None)
            second = steward._ensure_baseline_suite(self.settings, self.settings.repo_root, led, lambda _m: None)
        self.assertEqual(first, {"t.one": True})
        self.assertEqual(second, {"t.one": True})
        suite.assert_called_once()
        cached = self.settings.state_dir / "baselines" / "vCACHE.json"
        self.assertTrue(cached.is_file())


class AnchorRegressionGateTest(unittest.TestCase):
    """W-07 (anchor): post-switch baseline rerun rolls back a regressed deployment."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="molt-anchor-gate-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.settings = make_settings(self.tmp)
        for version in ("vPREV", "vNEW"):
            (self.settings.state_dir / "versions" / version / "src" / "molt").mkdir(parents=True, exist_ok=True)
        (self.tmp / "tests").mkdir(parents=True, exist_ok=True)
        self.anch = anchor.Anchor(self.settings, log=lambda _m: None)
        self.addCleanup(self.anch.led.close)

    def _version_src(self, _repo: Path, version: str) -> Path:
        return self.settings.state_dir / "versions" / version / "src"

    def _baseline(self, version: str, results: dict[str, bool]) -> None:
        path = self.settings.state_dir / "baselines" / f"{version}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(results), encoding="utf-8")

    def _prepare_pending(self, req_id: str = "REQ-ANCHOR-1") -> None:
        self.anch.led.set_meta("active_version", "vPREV")
        self.anch.led.set_meta("pending_version", "vNEW")
        self.anch.led.set_meta("pending_previous", "vPREV")
        self.anch.led.set_meta("pending_req", req_id)

    def test_regressed_deployment_rolls_back(self):
        self._baseline("vPREV", {"tests.test_a.T.test_ok": True})
        self._baseline("vNEW", {"tests.test_a.T.test_ok": False})
        self._prepare_pending()
        started: list[Path] = []
        with mock.patch.object(anchor.sandbox, "version_src", side_effect=self._version_src), mock.patch.object(
            self.anch, "_start_all", side_effect=lambda src: started.append(Path(src))
        ), mock.patch.object(self.anch, "_stop_all"), mock.patch.object(self.anch, "_wait_healthy", return_value=True):
            active = self.anch.handle_pending("vPREV")
        self.assertEqual(active, "vPREV")
        self.assertEqual(self.anch.led.get_meta("active_version", ""), "vPREV")
        self.assertEqual(self.anch.led.get_meta("deploy_failed", ""), "vNEW")
        self.assertEqual(self.anch.led.get_meta("deploy_failed_req", ""), "REQ-ANCHOR-1")
        self.assertEqual(len(started), 2)
        self.assertEqual(started[-1], self._version_src(self.tmp, "vPREV"))
        actions = [row["action"] for row in self.anch.led.rows("SELECT action FROM events ORDER BY id")]
        self.assertIn("deploy_regression_failed", actions)
        self.assertIn("deploy_failed", actions)
        self.assertNotIn("deploy_ok", actions)

    def test_healthy_deployment_without_regression_switches_active(self):
        self._baseline("vPREV", {"tests.test_a.T.test_ok": True})
        self._baseline("vNEW", {"tests.test_a.T.test_ok": True, "tests.auto.test_b.T.test_new": True})
        self._prepare_pending()
        with mock.patch.object(anchor.sandbox, "version_src", side_effect=self._version_src), mock.patch.object(
            self.anch, "_start_all"
        ), mock.patch.object(self.anch, "_stop_all"), mock.patch.object(self.anch, "_wait_healthy", return_value=True):
            active = self.anch.handle_pending("vPREV")
        self.assertEqual(active, "vNEW")
        self.assertEqual(self.anch.led.get_meta("active_version", ""), "vNEW")
        self.assertEqual(self.anch.led.get_meta("previous_version", ""), "vPREV")
        self.assertEqual(self.anch.led.get_meta("pending_version", ""), "")
        actions = [row["action"] for row in self.anch.led.rows("SELECT action FROM events ORDER BY id")]
        self.assertIn("deploy_ok", actions)
        self.assertNotIn("deploy_regression_failed", actions)

    def test_missing_previous_baseline_skips_gate(self):
        self._baseline("vNEW", {"tests.test_a.T.test_ok": False})
        self._prepare_pending()
        with mock.patch.object(anchor.sandbox, "version_src", side_effect=self._version_src), mock.patch.object(
            self.anch, "_start_all"
        ), mock.patch.object(self.anch, "_stop_all"), mock.patch.object(self.anch, "_wait_healthy", return_value=True):
            active = self.anch.handle_pending("vPREV")
        self.assertEqual(active, "vNEW")
        actions = [row["action"] for row in self.anch.led.rows("SELECT action FROM events ORDER BY id")]
        self.assertIn("deploy_ok", actions)

    def test_ensure_baseline_runs_once_and_caches(self):
        src = self._version_src(self.tmp, "vCACHED")
        (src / "molt").mkdir(parents=True, exist_ok=True)
        with mock.patch.object(regression, "run_suite", return_value={"t.suite": True}) as suite:
            first = self.anch._ensure_baseline("vCACHED", src)
            second = self.anch._ensure_baseline("vCACHED", src)
        self.assertEqual(first, {"t.suite": True})
        self.assertEqual(second, {"t.suite": True})
        suite.assert_called_once()
        self.assertTrue((self.settings.state_dir / "baselines" / "vCACHED.json").is_file())


if __name__ == "__main__":
    unittest.main()
