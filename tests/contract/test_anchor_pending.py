"""Contract: anchor.handle_pending switches snapshots in a temp repo and rolls back regressions."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from molt import anchor, sandbox

from .fakes import init_temp_repo, make_settings


class AnchorPendingContractTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="molt-contract-anchor-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = init_temp_repo(self.tmp / "repo")
        self.settings = make_settings(self.repo)
        self.prev_src = sandbox.snapshot_src(self.repo, "vC-PREV")
        self.new_src = sandbox.snapshot_src(self.repo, "vC-NEW")
        self.anch = anchor.Anchor(self.settings, log=lambda _m: None)
        self.addCleanup(self.anch.led.close)

    def _prepare(self, req_id: str) -> list[Path]:
        self.anch.led.set_meta("active_version", "vC-PREV")
        self.anch.led.set_meta("previous_version", "")
        self.anch.led.set_meta("pending_version", "vC-NEW")
        self.anch.led.set_meta("pending_previous", "vC-PREV")
        self.anch.led.set_meta("pending_req", req_id)
        self.anch._save_baseline("vC-PREV", {"tests.test_base.T.test_ok": True})
        started: list[Path] = []
        patches = [
            mock.patch.object(self.anch, "_start_all", side_effect=lambda src: started.append(Path(src))),
            mock.patch.object(self.anch, "_stop_all"),
            mock.patch.object(self.anch, "_wait_healthy", return_value=True),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return started

    def test_ensure_initial_version_snapshots_repo_and_starts_roles(self):
        other = tempfile.mkdtemp(prefix="molt-contract-anchor-init-")
        self.addCleanup(shutil.rmtree, other, ignore_errors=True)
        repo = init_temp_repo(Path(other) / "repo")
        anch = anchor.Anchor(make_settings(repo), log=lambda _m: None)
        self.addCleanup(anch.led.close)
        tag = anch.ensure_initial_version()
        self.assertEqual(tag, "v0")
        self.assertEqual(anch.led.get_meta("active_version", ""), "v0")
        self.assertTrue((anch.settings.state_dir / "versions" / "v0" / "src" / "molt" / "__init__.py").is_file())
        started: list[Path] = []
        with mock.patch.object(anch, "_start_all", side_effect=lambda src: started.append(Path(src))):
            anch.ensure_running()
        self.assertEqual(len(started), 1)
        self.assertEqual(started[0], anch.settings.state_dir / "versions" / "v0" / "src")
        actions = [row["action"] for row in anch.led.rows("SELECT action FROM events ORDER BY id")]
        self.assertIn("initial_version", actions)

    def test_healthy_pending_switches_active_and_keeps_audit_chain(self):
        started = self._prepare("REQ-ANCHOR-OK")
        self.anch._save_baseline("vC-NEW", {"tests.test_base.T.test_ok": True})
        active = self.anch.handle_pending("vC-PREV")
        self.assertEqual(active, "vC-NEW")
        self.assertEqual(self.anch.led.get_meta("active_version", ""), "vC-NEW")
        self.assertEqual(self.anch.led.get_meta("previous_version", ""), "vC-PREV")
        self.assertEqual(self.anch.led.get_meta("pending_version", ""), "")
        self.assertEqual(self.anch.led.get_meta("pending_req", ""), "")
        self.assertEqual(self.anch.led.get_meta("deploy_failed", ""), "")
        self.assertEqual(started[0], self.new_src)
        actions = [row["action"] for row in self.anch.led.rows("SELECT action FROM events ORDER BY id")]
        self.assertEqual(actions[-1], "deploy_ok")
        self.assertIn("deploy_started", actions)
        self.assertTrue(self.anch.led.verify_audit())

    def test_regressed_pending_rolls_back_to_previous_snapshot(self):
        started = self._prepare("REQ-ANCHOR-BAD")
        self.anch._save_baseline("vC-NEW", {"tests.test_base.T.test_ok": False})
        active = self.anch.handle_pending("vC-PREV")
        self.assertEqual(active, "vC-PREV")
        self.assertEqual(self.anch.led.get_meta("active_version", ""), "vC-PREV")
        self.assertEqual(self.anch.led.get_meta("pending_version", ""), "")
        self.assertEqual(self.anch.led.get_meta("deploy_failed", ""), "vC-NEW")
        self.assertEqual(self.anch.led.get_meta("deploy_failed_req", ""), "REQ-ANCHOR-BAD")
        self.assertEqual(len(started), 2)
        self.assertEqual(started[0], self.new_src)
        self.assertEqual(started[1], self.prev_src)
        events = self.anch.led.rows("SELECT action, details_json FROM events ORDER BY id")
        actions = [row["action"] for row in events]
        self.assertIn("deploy_regression_failed", actions)
        self.assertIn("deploy_failed", actions)
        self.assertNotIn("deploy_ok", actions)
        regression_event = [
            row for row in events if row["action"] == "deploy_regression_failed"
        ][-1]
        self.assertIn("tests.test_base.T.test_ok", str(regression_event["details_json"]))
        self.assertIn('"failure_class": "deploy_failed"', str(regression_event["details_json"]))
        self.assertTrue(self.anch.led.verify_audit())

    def test_missing_snapshot_refuses_deploy_and_marks_failure(self):
        self._prepare("REQ-ANCHOR-NOSNAP")
        self.anch.led.set_meta("pending_version", "vC-MISSING")
        active = self.anch.handle_pending("vC-PREV")
        self.assertEqual(active, "vC-PREV")
        self.assertEqual(self.anch.led.get_meta("deploy_failed", ""), "vC-MISSING")
        actions = [row["action"] for row in self.anch.led.rows("SELECT action FROM events ORDER BY id")]
        self.assertIn("deploy_failed", actions)
        self.assertNotIn("deploy_ok", actions)


if __name__ == "__main__":
    unittest.main()
