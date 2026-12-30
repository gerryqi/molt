"""Editable world sources: per-workspace overrides + console API."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from molt import world, workspace
from molt.config import Settings
from molt.ledger import Ledger

try:
    from fastapi.testclient import TestClient

    HAVE_TESTCLIENT = True
except Exception:  # pragma: no cover
    HAVE_TESTCLIENT = False
    TestClient = None  # type: ignore[assignment]


def _settings(tmp: Path) -> Settings:
    state = tmp / "state"
    state.mkdir(parents=True, exist_ok=True)
    return Settings(
        repo_root=tmp,
        requirements_dir=tmp / "requirements",
        state_dir=state,
        ledger_path=str(state / "ledger.sqlite"),
    )


class WorldSourceStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = _settings(self.tmp)

    def test_set_and_apply_overrides(self):
        entry = world.set_source_overrides(
            self.settings.state_dir,
            "self",
            github_watchlist=["owner/repo", "owner/repo", " a/b "],
            arxiv_queries=['all:"self-evolving"'],
        )
        self.assertEqual(entry["github_watchlist"], ["owner/repo", "a/b"])
        scoped = world.apply_source_overrides(self.settings, "self")
        self.assertEqual(scoped.github_watchlist, ("owner/repo", "a/b"))
        self.assertEqual(scoped.arxiv_queries, ('all:"self-evolving"',))
        # other workspaces are untouched
        self.assertEqual(self.settings, world.apply_source_overrides(self.settings, "nova-x"))

    def test_empty_list_clears_override(self):
        world.set_source_overrides(self.settings.state_dir, "self", github_watchlist=["owner/repo"])
        world.set_source_overrides(self.settings.state_dir, "self", github_watchlist=[])
        self.assertEqual(world.load_source_overrides(self.settings.state_dir), {})
        self.assertEqual(
            world.apply_source_overrides(self.settings, "self").github_watchlist,
            self.settings.github_watchlist,
        )

    def test_rejects_bad_repo_and_limits(self):
        with self.assertRaises(ValueError):
            world.set_source_overrides(self.settings.state_dir, "self", github_watchlist=["not a repo"])
        with self.assertRaises(ValueError):
            world.set_source_overrides(
                self.settings.state_dir, "self", github_watchlist=[f"owner/repo{i}" for i in range(31)]
            )

    def test_scoped_settings_applies_overrides_per_workspace(self):
        from molt import workshop

        root = self.tmp / "nova" / "nova-a"
        root.mkdir(parents=True, exist_ok=True)
        workspace.register_profile(
            self.settings.state_dir,
            "nova-a",
            {
                "mode": "nova",
                "root": str(root),
                "pkg": "nova_a",
                "project_name": "Nova A",
                "goal": "g",
                "status": "paused",
            },
        )
        self.addCleanup(lambda: workspace._CACHE.pop("nova-a", None))
        world.set_source_overrides(self.settings.state_dir, "self", github_watchlist=["self/only"])
        world.set_source_overrides(self.settings.state_dir, "nova-a", arxiv_queries=["all:robot"])
        self.assertEqual(workshop.scoped_settings(self.settings, "self").github_watchlist, ("self/only",))
        scoped = workshop.scoped_settings(self.settings, "nova-a")
        self.assertEqual(scoped.arxiv_queries, ("all:robot",))
        self.assertEqual(scoped.github_watchlist, self.settings.github_watchlist)


@unittest.skipUnless(HAVE_TESTCLIENT, "fastapi TestClient (httpx) not installed")
class WorldSourcesApiTest(unittest.TestCase):
    def setUp(self):
        from molt import auth, dashboard, runtime_settings

        self.tmp = Path(tempfile.mkdtemp())
        self.settings = _settings(self.tmp)
        try:
            self.client = TestClient(dashboard.create_app(self.settings))
        except TypeError as exc:
            self.skipTest(f"fastapi/starlette incompatible: {exc}")
        led = Ledger(self.settings.ledger_path)
        try:
            auth.ensure_defaults(led)
            auth.create_user(led, "op1", "secret1", "operator", "Op One")
            auth.create_user(led, "vw1", "secret1", "viewer", "Viewer One")
        finally:
            led.close()

    def login(self, user: str, pwd: str):
        return self.client.post("/api/auth/login", json={"username": user, "password": pwd})

    def test_permissions_and_update_roundtrip(self):
        self.login("vw1", "secret1")
        self.assertEqual(
            self.client.patch("/api/v1/sources", json={"github_watchlist": ["a/b"]}).status_code, 403
        )

        self.login("op1", "secret1")
        cache = self.settings.state_dir / "world_cache.json"
        cache.write_text("[]", encoding="utf-8")
        res = self.client.patch(
            "/api/v1/sources",
            json={"workspace": "self", "github_watchlist": ["owner/a"], "arxiv_queries": ["all:x"]},
        )
        self.assertEqual(res.status_code, 200)
        self.assertFalse(cache.exists())
        body = res.json()
        self.assertEqual(body["github_watchlist"], ["owner/a"])
        self.assertEqual(body["arxiv_queries"], ["all:x"])
        got = self.client.get("/api/v1/sources").json()
        self.assertEqual(got["github_watchlist"], ["owner/a"])
        self.assertEqual(got["workspace"], "self")
        bad = self.client.patch("/api/v1/sources", json={"github_watchlist": ["bad repo"]})
        self.assertEqual(bad.status_code, 400)
        unknown = self.client.patch("/api/v1/sources", json={"workspace": "nova-nope", "github_watchlist": ["a/b"]})
        self.assertEqual(unknown.status_code, 404)
        led = Ledger(self.settings.ledger_path)
        try:
            actions = [row["action"] for row in led.rows("SELECT action FROM events")]
        finally:
            led.close()
        self.assertIn("world_sources_updated", actions)


if __name__ == "__main__":
    unittest.main()
