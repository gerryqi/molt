"""Workshop lifecycle: list, mutex between host and incubating instances, CRUD."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from molt import console_actions, nova, runtime_settings, workshop, workspace
from molt.config import Settings
from molt.ledger import Ledger


def _settings(tmp: Path) -> Settings:
    state = tmp / "state"
    state.mkdir(parents=True, exist_ok=True)
    return Settings(
        repo_root=tmp,
        requirements_dir=tmp / "requirements",
        state_dir=state,
        ledger_path=str(state / "ledger.sqlite"),
    )


def _seed_ws(settings: Settings, pid: str, status: str = "incubating") -> None:
    root = settings.repo_root / "nova" / pid
    root.mkdir(parents=True, exist_ok=True)
    workspace.register_profile(
        settings.state_dir,
        pid,
        {
            "mode": "nova",
            "root": str(root),
            "pkg": pid.replace("-", "_"),
            "project_name": pid.title(),
            "goal": "demo goal",
            "status": status,
            "created_at": "2026-12-29T10:00:00Z",
            "created_by": "admin",
        },
    )


class WorkshopListTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = _settings(self.tmp)

    def test_host_row_first_and_mutex_shape(self):
        _seed_ws(self.settings, "nova-a")
        out = workshop.list_workspaces(self.settings)
        self.assertEqual(out["items"][0]["profile_id"], "self")
        self.assertEqual(out["items"][0]["mode"], "self")
        self.assertIn("mutex", out)
        self.assertTrue(out["mutex"]["self_running"])
        self.assertIn("nova-a", out["mutex"]["incubating_registered"])
        self.assertEqual(out["mutex"]["max_incubating"], 2)


class MutexTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = _settings(self.tmp)
        _seed_ws(self.settings, "nova-a", status="paused")
        led = Ledger(self.settings.ledger_path)
        try:
            runtime_settings.update_settings(led, {"nova.enabled": True}, "admin")
        finally:
            led.close()

    def _halted(self) -> bool:
        led = Ledger(self.settings.ledger_path)
        try:
            return str(led.get_meta(console_actions.HALT_KEY, "")) == "1"
        finally:
            led.close()

    def test_start_blocked_when_nova_disabled(self):
        led = Ledger(self.settings.ledger_path)
        try:
            runtime_settings.update_settings(led, {"nova.enabled": False}, "admin")
        finally:
            led.close()
        with self.assertRaises(workshop.WorkshopError):
            workshop.start(self.settings, "nova-a", username="admin")

    def test_start_incubating_stops_self(self):
        self.assertFalse(self._halted())
        res = workshop.start(self.settings, "nova-a", username="admin")
        self.assertTrue(res["stopped_self"])
        self.assertTrue(self._halted())

    def test_start_reopens_graduated_instance(self):
        _seed_ws(self.settings, "nova-done", status="graduated")
        led = Ledger(self.settings.ledger_path)
        try:
            led.set_meta("nova_stop.nova-done", "1")
        finally:
            led.close()
        res = workshop.start(self.settings, "nova-done", username="admin")
        self.assertEqual(res["status"], "incubating")
        rows = workspace.load_registry(self.settings.state_dir)
        self.assertEqual(rows["nova-done"]["status"], "incubating")
        led = Ledger(self.settings.ledger_path)
        try:
            self.assertEqual(led.get_meta("nova_stop.nova-done", ""), "")
            ev = [r for r in led.rows("SELECT action, workspace_id FROM events WHERE action='nova_reopened'")]
            self.assertTrue(ev)
            self.assertEqual(ev[-1]["workspace_id"], "nova-done")
        finally:
            led.close()

    def test_rearm_incubating_instance_also_stops_self(self):
        _seed_ws(self.settings, "nova-b", status="incubating")
        res = workshop.start(self.settings, "nova-b", username="admin")
        self.assertTrue(res["stopped_self"])
        self.assertTrue(self._halted())
        led = Ledger(self.settings.ledger_path)
        try:
            self.assertTrue(str(led.get_meta(console_actions.HALT_REASON_KEY, "")).startswith("mutex:"))
        finally:
            led.close()

    def test_start_self_pauses_running_incubating(self):
        _seed_ws(self.settings, "nova-b", status="incubating")
        res = workshop.start(self.settings, "self", username="admin")
        self.assertIn("nova-b", res["paused"])
        self.assertFalse(self._halted())
        rows = workspace.load_registry(self.settings.state_dir)
        self.assertEqual(rows["nova-b"]["status"], "paused")

    def test_parallel_limit(self):
        led = Ledger(self.settings.ledger_path)
        try:
            runtime_settings.update_settings(led, {workshop.MAX_INCUBATING_KEY: 1}, "admin")
        finally:
            led.close()
        _seed_ws(self.settings, "nova-c", status="incubating")
        with self.assertRaises(workshop.WorkshopError):
            workshop.start(self.settings, "nova-a", username="admin")

    def test_pause_incubating(self):
        workshop.start(self.settings, "nova-a", username="admin")
        res = workshop.pause(self.settings, "nova-a", username="admin")
        self.assertEqual(res["status"], "paused")
        rows = workspace.load_registry(self.settings.state_dir)
        self.assertEqual(rows["nova-a"]["status"], "paused")


class CrudTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = _settings(self.tmp)
        _seed_ws(self.settings, "nova-a", status="paused")

    def test_update_fields_and_root_immutable(self):
        workshop.update(self.settings, "nova-a", username="admin", fields={"project_name": "New", "llm_quota": 30})
        rows = workspace.load_registry(self.settings.state_dir)
        self.assertEqual(rows["nova-a"]["project_name"], "New")
        self.assertEqual(rows["nova-a"]["llm_quota"], 30)
        with self.assertRaises(workshop.WorkshopError):
            workshop.update(self.settings, "nova-a", username="admin", fields={"root": "/tmp/other"})

    def test_delete_archives_any_status_and_hides_from_list(self):
        _seed_ws(self.settings, "nova-b", status="incubating")
        res = workshop.delete(self.settings, "nova-b", username="admin")
        self.assertEqual(res["status"], "archived")
        self.assertEqual(workspace.load_registry(self.settings.state_dir)["nova-b"]["status"], "archived")
        listed = [row["profile_id"] for row in workshop.list_workspaces(self.settings)["items"]]
        self.assertNotIn("nova-b", listed)
        res = workshop.delete(self.settings, "nova-a", username="admin")
        self.assertEqual(res["status"], "archived")
        self.assertTrue((self.settings.repo_root / "nova" / "nova-a").is_dir())
        with self.assertRaises(workshop.WorkshopError):
            workshop.delete(self.settings, "self", username="admin")


if __name__ == "__main__":
    unittest.main()


class DetailAndBudgetTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = _settings(self.tmp)
        _seed_ws(self.settings, "nova-a", status="incubating")

    def test_detail_returns_scoped_payloads(self):
        out = workshop.detail(self.settings, "nova-a")
        self.assertEqual(out["workspace"], "nova-a")
        for key in ("seed", "sources", "features", "versions", "roles"):
            self.assertIn(key, out)
        self.assertIn("watchlist", out["sources"])
        self.assertIn("beats", out["roles"])

    def test_budget_share_divides_by_running(self):
        from molt import sandbox as _sb
        from molt.ledger import utcnow as _now

        _seed_ws(self.settings, "nova-b", status="incubating")
        led0 = Ledger(self.settings.ledger_path)
        for pid in ("nova-a", "nova-b"):
            led0.set_meta(_sb.heartbeat_key("nova", pid), f"1|{_now()}")
        led0.close()
        b = workshop.budget(self.settings)
        self.assertEqual(b["global_max"], 120)
        self.assertEqual(b["per_instance_share"], 60)
        led = Ledger(self.settings.ledger_path)
        try:
            self.assertEqual(nova.instance_quota(self.settings, led, "nova-a"), 60)
        finally:
            led.close()

    def test_quota_override_wins_when_smaller_pool(self):
        workshop.update(self.settings, "nova-a", username="admin", fields={"llm_quota": 12})
        led = Ledger(self.settings.ledger_path)
        try:
            self.assertEqual(nova.instance_quota(self.settings, led, "nova-a"), 12)
        finally:
            led.close()


class GuardStartTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = _settings(self.tmp)
        self.led = Ledger(self.settings.ledger_path)

    def tearDown(self):
        self.led.close()

    def test_cli_guard_blocks_fresh_sibling(self):
        from molt import sandbox

        _seed_ws(self.settings, "nova-a")
        self.assertIsNone(workshop.guard_start(self.settings, "self"))
        self.assertIsNone(workshop.guard_start(self.settings, "nova-a"))
        sandbox.write_heartbeat(self.led, "scout")
        self.assertIsNone(workshop.guard_start(self.settings, "self"))
        self.assertIn("self", workshop.guard_start(self.settings, "nova-a") or "")
        from molt.ledger import utcnow

        self.led.set_meta(sandbox.heartbeat_key("nova", "nova-a"), f"1|{utcnow()}")
        self.assertIn("nova-a", workshop.guard_start(self.settings, "self") or "")


class SpawnSupervisorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = _settings(self.tmp)

    def test_refuses_outside_git_repo(self):
        out = workshop.spawn_supervisor(self.settings, "self")
        self.assertFalse(out["spawned"])
        self.assertIn("git", out["reason"])

    def test_spawns_when_alive_is_false(self):
        import subprocess as sp

        (self.tmp / ".git").mkdir()
        fake = mock.Mock(pid=4242)
        with mock.patch.object(sp, "Popen", return_value=fake) as popen:
            out = workshop.spawn_supervisor(self.settings, "self")
        self.assertTrue(out["spawned"])
        self.assertEqual(out["pid"], 4242)
        cmd = popen.call_args[0][0]
        self.assertEqual(cmd[1:], ["-m", "molt", "anchor"])
        self.assertTrue(popen.call_args[1]["start_new_session"])

    def test_skip_when_already_alive(self):
        from molt import sandbox

        (self.tmp / ".git").mkdir()
        led = Ledger(self.settings.ledger_path)
        sandbox.write_heartbeat(led, "scout")
        led.close()
        out = workshop.spawn_supervisor(self.settings, "self")
        self.assertFalse(out["spawned"])
        self.assertEqual(out["reason"], "already running")
