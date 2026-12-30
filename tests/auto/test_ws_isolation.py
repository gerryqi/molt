"""1.6.1 workspace-isolation fixes: role switches gate the incubation supervisor,
experience promotion is workspace-scoped, scout idle meta keys are namespaced."""
from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

# import role modules while the environment still points at 'self' (their
# module-level profile snapshot must not see a test-only workspace)
from molt import artisan, experience, nova, runtime_settings, scout, steward, workspace
from molt.config import Settings
from molt.ledger import Ledger

NOW = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)


def _env(ws: str):
    return mock.patch.dict(os.environ, {workspace.WORKSPACE_ENV: ws})


class _WsCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / "state"
        self.state.mkdir(parents=True, exist_ok=True)
        for pid in ("nova-a", "nova-x", "nova-y"):
            workspace.register_profile(self.state, pid, {"mode": "nova", "pkg": pid.replace("-", "_")})
        patcher = mock.patch.dict(os.environ, {"MOLT_STATE_DIR": str(self.state)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.led = Ledger(str(self.state / "ledger.sqlite"))
        self.addCleanup(self.led.close)


class PromoteWorkspaceScopeTest(_WsCase):
    def _record(self, ws: str, evidence: str) -> dict:
        with _env(ws):
            return experience.record_episode(
                self.led,
                f"task {evidence} failed: tests failed",
                key="req:REQ-ISO",
                evidence_id=f"task:{evidence}",
                source="steward",
                now=NOW,
            )

    def test_promote_never_crosses_workspaces(self):
        # one episode per workspace under the same key: pooled they would reach
        # the 2-evidence lesson threshold, scoped they must not promote at all
        self._record("self", "1")
        self._record("nova-a", "3")
        with _env("nova-a"):
            self.assertEqual(experience.promote_pending(self.led), [])
        with _env("self"):
            self.assertEqual(experience.promote_pending(self.led), [])
        self.assertEqual(self.led.rows("SELECT * FROM knowledge WHERE kind = 'lesson'"), [])
        # second episode inside nova-a: only the instance's own evidence promotes
        self._record("nova-a", "4")
        lessons = self.led.rows("SELECT workspace_id, refs FROM knowledge WHERE kind = 'lesson'")
        self.assertEqual({r["workspace_id"] for r in lessons}, {"nova-a"})
        # self scanning afterwards must not count nova-a episodes either
        with _env("self"):
            self.assertEqual(experience.promote_pending(self.led), [])


class IdleKeyScopeTest(_WsCase):
    def test_idle_streak_keys_are_scoped(self):
        with _env("self"):
            self.assertEqual(scout.update_idle_streak(self.led, 0), 1)
            self.assertEqual(self.led.get_meta("scout_idle_streak"), "1")
        with _env("nova-x"):
            self.assertEqual(scout.update_idle_streak(self.led, 0), 1)
            self.assertEqual(self.led.get_meta("scout_idle_streak.nova-x"), "1")
            # host counter untouched by the instance pass
            self.assertEqual(self.led.get_meta("scout_idle_streak"), "1")
        with _env("self"):
            self.assertEqual(scout.update_idle_streak(self.led, 0), 2)

    def test_last_fresh_keys_are_scoped(self):
        with _env("nova-y"):
            scout.update_last_fresh(self.led, 1, now=100.0)
        self.assertEqual(self.led.get_meta("scout_last_fresh_ts.nova-y"), "100.000")
        self.assertEqual(self.led.get_meta("scout_last_fresh_ts", ""), "")


class IncubateRoleSwitchTest(_WsCase):
    def _summary(self, **switches):
        runtime_settings.update_settings(self.led, {"nova.enabled": True, **switches}, "tester")
        calls: list[str] = []
        with _env("nova-x"):
            with mock.patch.object(nova, "guard_breakers", return_value=""), mock.patch(
                "molt.llm.LLMClient"
            ), mock.patch(
                "molt.llm.ledger_trace_sink", return_value=None
            ), mock.patch.object(
                scout, "run_cycle", side_effect=lambda *a, **k: calls.append("scout") or {}
            ), mock.patch.object(
                steward, "tick", side_effect=lambda *a, **k: (calls.append("steward"), {"action": "idle"})[1]
            ), mock.patch.object(
                artisan, "run_once", side_effect=lambda *a, **k: calls.append("artisan") or None
            ):
                return calls, nova.incubate_once(self.settings(), self.led, lambda m: None, cycles=1)

    def settings(self) -> Settings:
        root = Path(self.tmp.name)
        return Settings(
            repo_root=root,
            requirements_dir=root / "requirements",
            state_dir=self.state,
            ledger_path=self.led.path if hasattr(self.led, "path") else str(self.state / "ledger.sqlite"),
        )

    def test_all_enabled_runs_every_stage(self):
        calls, summary = self._summary(**{"scout.enabled": True, "steward.enabled": True, "artisan.enabled": True})
        self.assertIn("scout", calls)
        self.assertIn("steward", calls)
        self.assertIn("artisan", calls)
        self.assertNotEqual(summary.get("scout"), "skipped_by_switch")

    def test_switches_skip_matching_stages(self):
        calls, summary = self._summary(
            **{"scout.enabled": False, "steward.enabled": True, "artisan.enabled": False}
        )
        self.assertNotIn("scout", calls)
        self.assertEqual(summary["scout"], "skipped_by_switch")
        self.assertIn("steward", calls)
        self.assertNotIn("artisan", calls)
        self.assertEqual(summary["artisan"], "skipped_by_switch")

    def test_steward_off_ends_pass_early(self):
        calls, summary = self._summary(**{"steward.enabled": False})
        self.assertIn("scout", calls)
        self.assertNotIn("steward", calls)
        self.assertEqual(summary["steward"], "skipped_by_switch")


if __name__ == "__main__":
    unittest.main()
