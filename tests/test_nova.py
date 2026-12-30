"""Nova incubation P2/P3: seeding, registry, workspace-scoped dispatch, graduation."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from molt import console_actions, nova, planner, runtime_settings, sandbox, workspace, world
from molt.config import Settings
from molt.ledger import Ledger

SEED = """slug: demo-app
name: Demo App
pkg: demo_app

一个命令行待办清单工具：支持新增、完成、列出待办，数据存 JSON 文件。
目标是孵化出可独立毕业的小型标准库 Python 项目。
"""


def _settings(tmp: Path) -> Settings:
    state = tmp / "state"
    state.mkdir(parents=True, exist_ok=True)
    return Settings(repo_root=tmp, requirements_dir=tmp / "requirements", state_dir=state,
                    ledger_path=str(state / "ledger.sqlite"))


def _add_task_ws(led: Ledger, rid: int, ws: str, status: str = "queued", title: str = "t") -> int:
    from molt.ledger import utcnow

    now = utcnow()
    cur = led.conn.execute(
        "INSERT INTO tasks(requirement_id, title, instructions, status, created_at, updated_at, workspace_id)"
        " VALUES (?, ?, '', ?, ?, ?, ?)",
        (rid, title, status, now, now, ws),
    )
    led.conn.commit()
    return int(cur.lastrowid or 0)


class ParseSeedTest(unittest.TestCase):
    def test_keys_and_goal(self):
        keys, goal = nova.parse_seed(SEED)
        self.assertEqual(keys["slug"], "demo-app")
        self.assertEqual(keys["pkg"], "demo_app")
        self.assertIn("命令行待办清单", goal)

    def test_freeform_without_header(self):
        keys, goal = nova.parse_seed("直接一段目标描述，没有任何键值行。" * 3)
        self.assertEqual(keys, {})
        self.assertTrue(goal)


class SeedLifecycleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = _settings(self.tmp)
        self.env = mock.patch.dict(os.environ, {"MOLT_NOVA_HOME": str(self.tmp / "nova-home")})
        self.env.start()
        self.addCleanup(self.env.stop)
        led = Ledger(self.settings.ledger_path)
        runtime_settings.update_settings(led, {"nova.enabled": True}, "admin")
        led.close()
        self.addCleanup(lambda: workspace._CACHE.pop("nova-demo-app", None))

    def _seed(self, text=SEED):
        return nova.seed_project(self.settings, text, username="admin")

    def test_gate_off_refuses_seed(self):
        led = Ledger(self.settings.ledger_path)
        runtime_settings.update_settings(led, {"nova.enabled": False}, "admin")
        led.close()
        with self.assertRaises(nova.NovaError):
            self._seed()

    def test_seed_creates_repo_and_registry(self):
        res = self._seed()
        self.assertEqual(res["profile_id"], "nova-demo-app")
        root = Path(res["root"])
        self.assertTrue((root / "seed" / "SEED.md").is_file())
        self.assertTrue((root / "src" / "demo_app" / "__init__.py").is_file())
        self.assertTrue((root / "demo_app_bootstrap.py").is_file())
        prof = workspace.get_profile("nova-demo-app", self.settings.state_dir)
        self.assertEqual(prof.mode, "nova")
        self.assertEqual(prof.deploy, "none")
        led = Ledger(self.settings.ledger_path)
        ev = led.rows("SELECT action, actor FROM events WHERE action='nova_seeded'")
        self.assertEqual(ev[0]["actor"], "admin")
        led.close()
        with self.assertRaises(nova.NovaError):  # duplicate slug rejected
            self._seed()

    def test_bad_seed_rejected(self):
        with self.assertRaises(nova.NovaError):
            nova.seed_project(self.settings, "slug: Bad Slug!\n\n目标描述足够长的内容要超过二十个字才行哦" * 2,
                              username="admin")
        with self.assertRaises(nova.NovaError):
            nova.seed_project(self.settings, "slug: ok-name\n\n太短", username="admin")

    def test_graduate_flow(self):
        res = self._seed()
        pid = res["profile_id"]
        led = Ledger(self.settings.ledger_path)
        rid = led.add_requirement({"req_id": "REQN-X-1", "title": "t", "workspace_id": pid})
        _add_task_ws(led, rid, pid)
        with self.assertRaises(nova.NovaError):  # open task blocks graduation
            nova.graduate(self.settings, pid, "admin")
        led.conn.execute("DELETE FROM tasks")
        led.conn.commit()
        led.close()
        out = nova.graduate(self.settings, pid, "admin")
        self.assertEqual(out["status"], "graduated")
        self.assertTrue(out["tag"].startswith("graduated-"))
        rows = workspace.load_registry(self.settings.state_dir)
        self.assertEqual(rows[pid]["status"], "graduated")

    def test_instances_view_reports_workspace_stats(self):
        res = self._seed()
        pid = res["profile_id"]
        led = Ledger(self.settings.ledger_path)
        led.add_requirement({"req_id": "REQN-V-1", "title": "v", "workspace_id": pid, "status": "deployed"})
        led.close()
        items = {row["profile_id"]: row for row in nova.instances(self.settings)}
        self.assertIn(pid, items)
        self.assertEqual(items[pid]["requirements"].get("deployed"), 1)
        self.assertTrue(items[pid]["head"])
        # P4 governance view: quota usage + breaker state are reported
        self.assertEqual(items[pid]["today_llm"], 0)
        self.assertGreater(items[pid]["llm_quota"], 0)
        self.assertEqual(items[pid]["breaker"], "")


class FeedRoutingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = _settings(self.tmp)

    def tearDown(self):
        workspace._CACHE.pop("nova-feed", None)

    def test_unknown_workspace_rejected(self):
        with self.assertRaises(ValueError):
            console_actions.feed_item(self.settings, text="这是一条足够长的投料内容用于验证路由逻辑 correctness",
                                      username="admin", workspace_id="nova-nope")

    def test_targeted_feed_lands_in_instance_inbox(self):
        workspace.register_profile(self.settings.state_dir, "nova-feed",
                                   {"mode": "nova", "root": str(self.tmp / "x"), "pkg": "feedapp"})
        out = console_actions.feed_item(self.settings, text="这是一条足够长的投料内容用于验证路由逻辑 correctness",
                                        username="admin", workspace_id="nova-feed")
        self.assertTrue(out.get("ok", True))
        inbox = self.settings.state_dir / "world_feed.nova-feed.json"
        self.assertTrue(inbox.is_file())
        self.assertIn("operator:", inbox.read_text(encoding="utf-8"))
        # self inbox untouched
        self.assertFalse((self.settings.state_dir / "world_feed.json").exists())


class WorkspaceScopingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = _settings(self.tmp)
        self.led = Ledger(self.settings.ledger_path)
        self.addCleanup(self.led.close)

    def test_claim_scoped_by_workspace(self):
        rid_nova = self.led.add_requirement({"req_id": "REQN-B", "title": "b", "workspace_id": "nova-x"})
        rid_self = self.led.add_requirement({"req_id": "REQ-A", "title": "a"})
        t_b = _add_task_ws(self.led, rid_nova, "nova-x")
        t_a = _add_task_ws(self.led, rid_self, "self")
        got_nova = self.led.claim_next_queued_task("w", workspace_id="nova-x")
        self.assertEqual(got_nova["id"], t_b)
        got_self = self.led.claim_next_queued_task("w")
        self.assertEqual(got_self["id"], t_a)

    def test_list_requirements_default_scoped_and_all(self):
        self.led.add_requirement({"req_id": "REQ-1", "title": "x"})
        self.led.add_requirement({"req_id": "REQN-2", "title": "y", "workspace_id": "nova-x"})
        self.assertEqual(len(self.led.list_requirements()), 1)
        self.assertEqual(len(self.led.list_requirements(workspace_id="")), 2)
        self.assertEqual(len(self.led.list_requirements(workspace_id="nova-x")), 1)

    def test_req_prefix_nova(self):
        nova_profile = workspace.WorkspaceProfile(id="nova-x", mode="nova", pkg="app")
        with mock.patch.object(planner, "_PROFILE", nova_profile):
            self.assertEqual(planner._req_prefix(), "REQN")
        self.assertEqual(planner._req_prefix(), "REQ")

    def test_heartbeat_key_scoping(self):
        self.assertEqual(sandbox.heartbeat_key("scout"), "scout_heartbeat")
        self.assertEqual(sandbox.heartbeat_key("scout", "nova-x"), "scout_heartbeat.nova-x")

    def test_world_files_namespaced(self):
        self.assertEqual(world._scoped_state_name("world_cache.json"), "world_cache.json")
        with mock.patch.object(world._workspace, "current_id", return_value="nova-x"):
            self.assertEqual(world._scoped_state_name("world_cache.json"), "world_cache.nova-x.json")
            self.assertEqual(world._scoped_state_name("world_feed.json"), "world_feed.nova-x.json")

    def test_cli_module_import_does_not_freeze_role_profiles(self):
        import subprocess
        import sys

        root = Path(__file__).resolve().parents[1]
        code = (
            "import sys; sys.path.insert(0, 'src'); import molt.__main__; "
            "print('molt.sandbox' in sys.modules, 'molt.planner' in sys.modules, "
            "'molt.steward' in sys.modules, 'molt.artisan' in sys.modules)"
        )
        out = subprocess.run(
            [sys.executable, "-c", code], cwd=str(root), capture_output=True, text=True, timeout=60
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "False False False False")

    def test_heartbeat_keys_follow_env_workspace_after_import(self):
        # sandbox.PROFILE is frozen at import ('self'); heartbeat/activity keys must still
        # follow the live MOLT_WORKSPACE so an incubated supervisor never writes host keys.
        self.assertEqual(sandbox.heartbeat_key("nova"), "nova_heartbeat")
        with mock.patch.dict(os.environ, {workspace.WORKSPACE_ENV: "nova-x"}):
            self.assertEqual(sandbox.heartbeat_key("nova"), "nova_heartbeat.nova-x")
            self.assertEqual(sandbox.activity_key("scout"), "scout_activity.nova-x")

    def test_supervise_refuses_stale_frozen_profile(self):
        self.settings.state_dir.mkdir(parents=True, exist_ok=True)
        workspace.register_profile(
            self.settings.state_dir,
            "nova-x",
            {"mode": "nova", "root": str(self.tmp / "nova-x"), "pkg": "nova_x", "status": "incubating"},
        )
        self.addCleanup(lambda: workspace._CACHE.pop("nova-x", None))
        with mock.patch.dict(os.environ, {workspace.WORKSPACE_ENV: "nova-x"}):
            with self.assertRaises(nova.NovaError):
                nova.supervise(self.settings, "nova-x", 60, lambda _m: None)

    def test_supervise_writes_namespaced_heartbeat(self):
        self.settings.state_dir.mkdir(parents=True, exist_ok=True)
        profile = workspace.register_profile(
            self.settings.state_dir,
            "nova-x",
            {"mode": "nova", "root": str(self.tmp / "nova-x"), "pkg": "nova_x", "status": "incubating"},
        )
        self.addCleanup(lambda: workspace._CACHE.pop("nova-x", None))
        led = Ledger(self.settings.ledger_path)
        try:
            led.set_meta("nova_stop.nova-x", "1")
        finally:
            led.close()
        written: list[str] = []
        original = sandbox.write_heartbeat

        def spy(hb_led, role, pid=None):
            written.append(sandbox.heartbeat_key(role))
            original(hb_led, role, pid=pid)

        with mock.patch.dict(os.environ, {workspace.WORKSPACE_ENV: "nova-x"}), mock.patch.object(
            sandbox, "PROFILE", profile
        ), mock.patch.object(sandbox, "write_heartbeat", side_effect=spy):
            nova.supervise(self.settings, "nova-x", 60, lambda _m: None)
        self.assertIn("nova_heartbeat.nova-x", written)
        led = Ledger(self.settings.ledger_path)
        try:
            self.assertEqual(led.get_meta("nova_heartbeat", ""), "")
            # the supervisor clears its heartbeat on exit so the workshop row flips to paused at once
            self.assertEqual(led.get_meta("nova_heartbeat.nova-x", ""), "")
            self.assertEqual(led.get_meta("nova_supervisor.nova-x", ""), "")
        finally:
            led.close()


class BreakerGovernanceTest(unittest.TestCase):
    """P4: quota/failure breakers, resume, graduation memo, feed guard."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = _settings(self.tmp)
        self.env = mock.patch.dict(os.environ, {"MOLT_NOVA_HOME": str(self.tmp / "nova-home")})
        self.env.start()
        self.addCleanup(self.env.stop)
        led = Ledger(self.settings.ledger_path)
        runtime_settings.update_settings(led, {"nova.enabled": True}, "admin")
        led.close()
        self.addCleanup(lambda: workspace._CACHE.pop("nova-demo-app", None))
        self.pid = nova.seed_project(self.settings, SEED, username="admin")["profile_id"]

    def _trace(self, n: int) -> None:
        led = Ledger(self.settings.ledger_path)
        for _ in range(n):
            led.add_llm_trace({"role": "artisan", "purpose": "p", "workspace_id": self.pid})
        led.close()

    def test_quota_breaker_pauses(self):
        led = Ledger(self.settings.ledger_path)
        runtime_settings.update_settings(led, {"nova.daily_llm_calls_per_instance": 2}, "admin")
        led.close()
        self.assertEqual(nova.guard_breakers(self.settings, Ledger(self.settings.ledger_path), self.pid), "")
        self._trace(3)
        led = Ledger(self.settings.ledger_path)
        reason = nova.guard_breakers(self.settings, led, self.pid)
        self.assertIn("quota", reason)
        self.addCleanup(led.close)
        nova.update_status(self.settings, self.pid, "paused", "system", reason=reason)
        rows = workspace.load_registry(self.settings.state_dir)
        self.assertEqual(rows[self.pid]["status"], "paused")
        with self.assertRaises(nova.NovaError):  # only paused instances can graduate
            nova.graduate(self.settings, self.pid, "admin")

    def test_failure_breaker_pauses(self):
        led = Ledger(self.settings.ledger_path)
        self.addCleanup(led.close)
        rid = led.add_requirement({"req_id": "REQN-F-1", "title": "f", "workspace_id": self.pid})
        self.assertEqual(nova.guard_breakers(self.settings, led, self.pid), "")
        _add_task_ws(led, rid, self.pid, status="merged", title="m1")
        for i in range(3):
            _add_task_ws(led, rid, self.pid, status="failed", title=f"f{i}")
        led.conn.execute("UPDATE tasks SET id = id + 100 WHERE status='failed'")  # keep order deterministic
        led.conn.commit()
        reason = nova.guard_breakers(self.settings, led, self.pid)
        self.assertIn("failures", reason)

    def test_resume_flow(self):
        led = Ledger(self.settings.ledger_path)
        rid = led.add_requirement({"req_id": "REQN-R-1", "title": "r", "workspace_id": self.pid})
        last_task = _add_task_ws(led, rid, self.pid, status="failed", title="f-last")
        led.set_meta(f"nova_stop.{self.pid}", "1")
        led.close()
        nova.update_status(self.settings, self.pid, "paused", "system", reason="test")
        out = nova.resume(self.settings, self.pid, "admin")
        self.assertEqual(out["status"], "incubating")
        self.assertEqual(out["streak_reset_task"], last_task)
        led = Ledger(self.settings.ledger_path)
        self.assertEqual(led.get_meta(f"nova_stop.{self.pid}", ""), "")
        # streak re-anchored: old failures no longer count, breaker is clear again
        self.assertEqual(nova._failure_streak(led, self.pid), 0)
        self.assertEqual(nova.guard_breakers(self.settings, led, self.pid), "")
        led.close()
        with self.assertRaises(nova.NovaError):  # not paused anymore
            nova.resume(self.settings, self.pid, "admin")

    def test_graduation_memo_and_tag(self):
        led = Ledger(self.settings.ledger_path)
        led.add_requirement({"req_id": "REQN-G-1", "title": "g", "workspace_id": self.pid, "status": "deployed"})
        led.close()
        out = nova.graduate(self.settings, self.pid, "admin")
        root = Path(out["root"]) if "root" in out else Path(workspace.load_registry(self.settings.state_dir)[self.pid]["root"])
        memo = (root / "GRADUATION.md").read_text(encoding="utf-8")
        self.assertIn(out["tag"], memo)
        self.assertIn("毕业报告", memo)
        self.assertIn("deployed:1", memo)
        head = nova._git(root, "rev-parse", "HEAD")
        subject = nova._git(root, "log", "-1", "--format=%s")
        self.assertIn("graduation report", subject)
        self.assertTrue(head)
        # second graduation attempt rejected (status guard)
        with self.assertRaises(nova.NovaError):
            nova.graduate(self.settings, self.pid, "admin")

    def test_feed_rejects_non_incubating(self):
        nova.update_status(self.settings, self.pid, "paused", "system", reason="test")
        with self.assertRaises(console_actions.ActionError):
            console_actions.feed_item(self.settings, text="这条投料不应进入已熔断实例的世界收件箱，长度绝对超过二十个字。",
                                      username="admin", workspace_id=self.pid)


if __name__ == "__main__":
    unittest.main()
