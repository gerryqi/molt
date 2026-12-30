"""Workspace-detail tabs must be scoped to the selected workspace (counts, seeds, features, versions)."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from molt import api, planner, runtime_settings, world, workshop, workspace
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


class StatusCountsScopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = _settings(self.tmp)
        led = Ledger(self.settings.ledger_path)
        try:
            self._req(led, "REQ-S-1", "self", "proposed")
            self._req(led, "REQN-N-1", "nova-a", "proposed")
            self._req(led, "REQN-N-2", "nova-a", "blocked")
            with mock.patch.dict(os.environ, {workspace.WORKSPACE_ENV: "self"}):
                self.s_tasks = [
                    led.add_task(1, "s", "i"),
                ]
            with mock.patch.dict(os.environ, {workspace.WORKSPACE_ENV: "nova-a"}):
                self.n_tasks = [
                    led.add_task(2, "n", "i"),
                    led.add_task(3, "n", "i"),
                ]
            with mock.patch.dict(os.environ, {workspace.WORKSPACE_ENV: "self"}):
                led.add_knowledge("self lesson", kind="lesson", source="system")
            with mock.patch.dict(os.environ, {workspace.WORKSPACE_ENV: "nova-a"}):
                led.add_knowledge("nova lesson", kind="lesson", source="system")
                led.add_knowledge("nova episode", kind="episode", source="system")
        finally:
            led.close()

    @staticmethod
    def _req(led: Ledger, req_id: str, wid: str, status: str) -> None:
        led.add_requirement(
            {
                "req_id": req_id,
                "title": req_id,
                "source": "arxiv",
                "source_url": "u",
                "priority": "medium",
                "status": status,
                "acceptance": ["a"],
                "workspace_id": wid,
            }
        )

    def test_requirement_status_counts_are_workspace_scoped(self):
        listing = api.list_requirements(self.settings, workspace="nova-a")
        self.assertEqual(listing["total"], 2)
        self.assertEqual({s["status"]: s["count"] for s in listing["statuses"]}, {"proposed": 1, "blocked": 1})
        host = api.list_requirements(self.settings, workspace="self")
        self.assertEqual({s["status"]: s["count"] for s in host["statuses"]}, {"proposed": 1})

    def test_task_status_counts_are_workspace_scoped(self):
        listing = api.list_tasks(self.settings, workspace="nova-a")
        self.assertEqual(listing["total"], 2)
        self.assertEqual({s["status"]: s["count"] for s in listing["statuses"]}, {"queued": 2})
        host = api.list_tasks(self.settings, workspace="self")
        self.assertEqual({s["status"]: s["count"] for s in host["statuses"]}, {"queued": 1})

    def test_knowledge_kind_counts_are_workspace_scoped(self):
        listing = api.list_knowledge(self.settings, workspace="nova-a")
        self.assertEqual(listing["total"], 2)
        self.assertEqual({k["kind"]: k["count"] for k in listing["kinds"]}, {"lesson": 1, "episode": 1})
        host = api.list_knowledge(self.settings, workspace="self")
        self.assertEqual({k["kind"]: k["count"] for k in host["kinds"]}, {"lesson": 1})


class SeedVersionScopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = _settings(self.tmp)
        self.nova_root = self.tmp / "nova" / "nova-a"
        (self.nova_root / "seed").mkdir(parents=True)
        (self.nova_root / "seed" / "SEED.md").write_text("# Nova\n\n## 目标\n\n对 nova 目标足够长的描述文本。\n", encoding="utf-8")
        (self.tmp / "seed").mkdir()
        (self.tmp / "seed" / "SEED.md").write_text("# Self\n\n## 目标\n\n对宿主目标足够长的描述文本。\n", encoding="utf-8")
        workspace.register_profile(
            self.settings.state_dir,
            "nova-a",
            {"mode": "nova", "root": str(self.nova_root), "pkg": "nova_a", "status": "incubating"},
        )
        self.addCleanup(lambda: workspace._CACHE.pop("nova-a", None))

    def test_seed_versions_are_per_workspace(self):
        host = api.get_seed(self.settings, workspace="self")
        self.assertEqual(len(host["versions"]), 1)
        scoped = workshop.scoped_settings(self.settings, "nova-a")
        nova = api.get_seed(scoped, workspace="nova-a")
        self.assertEqual(len(nova["versions"]), 1)
        self.assertNotEqual(nova["versions"][0]["sha256"], host["versions"][0]["sha256"])
        # re-reading host seed must not be confused by the nova row
        again = api.get_seed(self.settings, workspace="self")
        self.assertEqual(len(again["versions"]), 1)
        self.assertEqual(again["versions"][0]["sha256"], host["versions"][0]["sha256"])

    def test_save_seed_records_version_for_workspace(self):
        led = Ledger(self.settings.ledger_path)
        try:
            runtime_settings.update_settings(led, {"seed_auto_review.enabled": False}, "tester")
        finally:
            led.close()
        scoped = workshop.scoped_settings(self.settings, "nova-a")
        api.get_seed(scoped, workspace="nova-a")  # records the initial v1 for the instance
        from molt import console_actions

        res = console_actions.save_seed(
            scoped, "# Nova v2\n\n## 目标\n\n更新后的 nova 目标描述文本内容。\n", username="admin", workspace_id="nova-a"
        )
        self.assertEqual(res["seed_version"], 2)
        led = Ledger(self.settings.ledger_path)
        try:
            self.assertEqual([r["workspace_id"] for r in led.list_seed_versions(10, "nova-a")], ["nova-a", "nova-a"])
            host_rows = led.list_seed_versions(10, "self")
            self.assertEqual(host_rows, [])  # instance seed saves never land in the host log
        finally:
            led.close()


class FeatureTreeScopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = _settings(self.tmp)
        for root, fid in ((self.tmp, "F-001"), (self.tmp / "nova" / "nova-a", "F-901")):
            (root / "features").mkdir(parents=True, exist_ok=True)
            (root / "features" / f"{fid}-root.md").write_text(
                f"# {fid} 节点\n\nid: {fid}\nparent:\ntitle: 节点 {fid}\nstatus: seed\ndeps:\n\n## 验收标准\n\n- ok\n",
                encoding="utf-8",
            )
        self.nova_root = self.tmp / "nova" / "nova-a"
        workspace.register_profile(
            self.settings.state_dir,
            "nova-a",
            {"mode": "nova", "root": str(self.nova_root), "pkg": "nova_a", "status": "incubating"},
        )
        self.addCleanup(lambda: workspace._CACHE.pop("nova-a", None))

    def test_syncing_instance_tree_keeps_host_cache(self):
        host = api.get_features(self.settings, workspace="self")
        self.assertEqual([i["id"] for i in host["items"]], ["F-001"])
        scoped = workshop.scoped_settings(self.settings, "nova-a")
        inst = api.get_features(scoped, workspace="nova-a")
        self.assertEqual([i["id"] for i in inst["items"]], ["F-901"])
        host_again = api.get_features(self.settings, workspace="self")
        self.assertEqual([i["id"] for i in host_again["items"]], ["F-001"])


class VersionsGitTest(unittest.TestCase):
    def test_instance_versions_expose_git_history(self):
        import subprocess

        tmp = Path(tempfile.mkdtemp())
        repo = tmp / "nova" / "nova-a"
        repo.mkdir(parents=True)
        subprocess.run(["git", "-C", str(repo), "init", "-q", "-b", "main"], check=True)
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                        "--allow-empty", "-m", "nova: seed"], check=True)
        settings = _settings(tmp)
        settings = Settings(
            repo_root=repo,
            requirements_dir=repo / "requirements",
            state_dir=settings.state_dir,
            ledger_path=settings.ledger_path,
        )
        payload = api.list_versions(settings, workspace="nova-a")
        self.assertEqual(payload["items"], [])
        self.assertEqual(payload["meta"]["active_version"], "")
        self.assertGreaterEqual(len(payload["git_commits"]), 1)
        self.assertIn("seed", payload["git_commits"][0]["subject"])


class SourcesAndEventsScopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = _settings(self.tmp)
        led = Ledger(self.settings.ledger_path)
        try:
            led.audit("scout", "cycle_done", "scout:cycle", {"fetched": 3, "fresh": 1,
                      "per_source": {"github": {"count": 3, "errors": 0}}}, workspace_id="self")
            led.audit("scout", "cycle_done", "scout:cycle", {"fetched": 8, "fresh": 2,
                      "per_source": {"github": {"count": 8, "errors": 1}}}, workspace_id="nova-a")
            led.mark_seen(["gh:1", "gh:2"], workspace_id="self")
            led.mark_seen(["gh:9"], workspace_id="nova-a")
            led.audit("scout", "cycle_failed", "scout:cycle", {"error": "boom"}, workspace_id="nova-a")
        finally:
            led.close()
        (self.settings.state_dir / "world_cursors.json").write_text('{"all:self": "2026-01-01"}', encoding="utf-8")
        (self.settings.state_dir / "world_cursors.nova-a.json").write_text(
            '{"all:nova": "2026-02-02"}', encoding="utf-8"
        )

    def test_sources_cycles_seen_and_cursors_are_workspace_scoped(self):
        host = api.get_sources(self.settings, workspace="self")
        self.assertEqual(host["seen_count"], 2)
        self.assertEqual(len(host["cycles"]), 1)
        self.assertEqual(host["cycles"][0]["fetched"], 3)
        self.assertEqual(host["cursors"], {"all:self": "2026-01-01"})
        self.assertEqual({s["name"]: s["count"] for s in host["sources"]}["github"], 3)

        nova = api.get_sources(self.settings, workspace="nova-a")
        self.assertEqual(nova["seen_count"], 1)
        self.assertEqual(len(nova["cycles"]), 2)
        self.assertEqual(nova["cycles"][0]["action"], "cycle_failed")
        self.assertEqual(nova["cycles"][1]["fetched"], 8)
        self.assertEqual(nova["cursors"], {"all:nova": "2026-02-02"})
        self.assertEqual({s["name"]: s for s in nova["sources"]}["github"], {"name": "github", "count": 8, "errors": 1})

    def test_event_list_and_actor_counts_are_workspace_scoped(self):
        nova = api.list_events(self.settings, workspace="nova-a")
        self.assertEqual({e["action"] for e in nova["items"]}, {"cycle_done", "cycle_failed"})
        self.assertEqual({a["actor"]: a["count"] for a in nova["actors"]}, {"scout": 2})
        host = api.list_events(self.settings, workspace="self")
        self.assertEqual({a["actor"]: a["count"] for a in host["actors"]}, {"scout": 1})


class PauseImmediateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = _settings(self.tmp)
        nova_root = self.tmp / "nova" / "nova-a"
        nova_root.mkdir(parents=True)
        workspace.register_profile(
            self.settings.state_dir,
            "nova-a",
            {"mode": "nova", "root": str(nova_root), "pkg": "nova_a", "status": "incubating"},
        )
        self.addCleanup(lambda: workspace._CACHE.pop("nova-a", None))
        led = Ledger(self.settings.ledger_path)
        try:
            runtime_settings.update_settings(led, {"nova.enabled": True}, "admin")
            led.set_meta("molt_halted", "1")
            led.set_meta("molt_halt_reason", "operator_stop")
            led.set_meta("nova_heartbeat.nova-a", f"1|{__import__('molt.ledger', fromlist=['utcnow']).utcnow()}")
        finally:
            led.close()

    def test_pause_works_while_host_paused_and_flips_alive_immediately(self):
        before = workshop.list_workspaces(self.settings)
        row = next(i for i in before["items"] if i["profile_id"] == "nova-a")
        self.assertTrue(row["alive"])
        res = workshop.pause(self.settings, "nova-a", username="admin")
        self.assertEqual(res["status"], "paused")
        after = workshop.list_workspaces(self.settings)
        row2 = next(i for i in after["items"] if i["profile_id"] == "nova-a")
        self.assertFalse(row2["alive"])
        self.assertEqual(row2["status"], "paused")
        self.assertIsNone(row2["heartbeats"]["nova"])
        led = Ledger(self.settings.ledger_path)
        try:
            self.assertEqual(led.get_meta("nova_stop.nova-a", ""), "1")
            ev = [r for r in led.rows("SELECT workspace_id FROM events WHERE action='workshop.pause'")][-1]
            self.assertEqual(ev["workspace_id"], "nova-a")
        finally:
            led.close()


class SeedInfoScopeTest(unittest.TestCase):
    def test_instance_seed_without_header_reports_nova_mode_and_workspace(self):
        tmp = Path(tempfile.mkdtemp())
        settings = _settings(tmp)
        nova_root = tmp / "nova" / "nova-a"
        (nova_root / "seed").mkdir(parents=True)
        (nova_root / "seed" / "SEED.md").write_text(
            "slug: nova-a\nname: Nova\npkg: nova_a\n\n做一个小工具，目标描述超过二十个字符用于测试。\n",
            encoding="utf-8",
        )
        workspace.register_profile(
            settings.state_dir,
            "nova-a",
            {"mode": "nova", "root": str(nova_root), "pkg": "nova_a", "status": "incubating"},
        )
        self.addCleanup(lambda: workspace._CACHE.pop("nova-a", None))
        scoped = workshop.scoped_settings(settings, "nova-a")
        payload = api.get_seed(scoped, workspace="nova-a")
        self.assertEqual(payload["mode"], "nova")
        self.assertEqual(payload["workspace"], "nova-a")
        self.assertEqual(len(payload["versions"]), 1)
        self.assertEqual(payload["versions"][0]["mode"], "nova")
        self.assertEqual(payload["versions"][0]["workspace"], "nova-a")


class NovaDraftValidationTest(unittest.TestCase):
    def test_nova_draft_allows_declared_new_module_and_new_symbols(self):
        profile = workspace._build({"id": "nova-temp", "pkg": "temp_convert", "mode": "nova", "root": "/tmp/x"})
        with mock.patch.object(planner, "_PROFILE", profile):
            planner.LAST_REJECTED.clear()
            draft = (
                "src/temp_convert/convert.py 提供 celsius_to_fahrenheit() / fahrenheit_to_celsius() 函数，"
                "tests/test_convert.py 覆盖换算精度。"
            )
            self.assertTrue(planner.validate_draft(draft))
        with mock.patch.object(planner, "_PROFILE", profile):
            planner.LAST_REJECTED.clear()
            self.assertFalse(planner.validate_draft("修改 src/temp_convert/UPPER.py 的转换逻辑。"))
            self.assertEqual(planner.LAST_REJECTED[-1]["reason"], "unknown_path")


class FeedDurabilityTest(unittest.TestCase):
    def test_unseen_feed_item_stays_queued_for_next_cycle(self):
        tmp = Path(tempfile.mkdtemp())
        settings = _settings(tmp)
        world.append_feed_item(settings.state_dir, {
            "external_id": "operator:keep", "source": "operator", "title": "t", "url": "",
            "summary": "s", "published": "2026-01-01",
        })
        with mock.patch.object(world, "fetch_arxiv", return_value=[]), mock.patch.object(
            world, "fetch_github", return_value=[]
        ), mock.patch.object(world, "fetch_arxiv_rss", return_value=[]):
            first = world.collect_world(settings, refresh_seconds=3600, seen_check=lambda _eid: False)
            self.assertIn("operator:keep", {i["external_id"] for i in first})
            inbox = json.loads((settings.state_dir / "world_feed.json").read_text(encoding="utf-8"))
            self.assertEqual([i["external_id"] for i in inbox["items"]], ["operator:keep"])
            # once the ledger says it is seen, the next cycle drops it and prunes the inbox
            second = world.collect_world(settings, refresh_seconds=3600, seen_check=lambda _eid: True)
            self.assertNotIn("operator:keep", {i["external_id"] for i in second})
            inbox2 = json.loads((settings.state_dir / "world_feed.json").read_text(encoding="utf-8"))
            self.assertEqual(inbox2["items"], [])


if __name__ == "__main__":
    unittest.main()
