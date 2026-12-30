"""Workshop API permission matrix (skips when fastapi TestClient is unavailable)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

try:
    from fastapi.testclient import TestClient

    HAVE_TESTCLIENT = True
except Exception:  # pragma: no cover
    HAVE_TESTCLIENT = False
    TestClient = None  # type: ignore[assignment]

from molt import workspace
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


@unittest.skipUnless(HAVE_TESTCLIENT, "fastapi TestClient (httpx) not installed")
class WorkshopApiPermissionTest(unittest.TestCase):
    def setUp(self):
        from molt import dashboard

        self.tmp = Path(tempfile.mkdtemp())
        self.settings = _settings(self.tmp)
        root = self.tmp / "nova" / "nova-a"
        root.mkdir(parents=True, exist_ok=True)
        workspace.register_profile(
            self.settings.state_dir,
            "nova-a",
            {"mode": "nova", "root": str(root), "pkg": "nova_a", "project_name": "Nova A",
             "goal": "g", "status": "paused", "created_at": "", "created_by": "admin"},
        )
        self.client = None
        try:
            self.client = TestClient(dashboard.create_app(self.settings))
        except TypeError as exc:  # 老 fastapi/starlette 组合（如 E: 盘解释器）构造即炸
            self.skipTest(f"fastapi/starlette incompatible: {exc}")
        led = Ledger(self.settings.ledger_path)
        try:
            from molt import auth

            auth.ensure_defaults(led)
            auth.create_user(led, "op1", "secret1", "operator", "Op One")
            auth.create_user(led, "vw1", "secret1", "viewer", "Viewer One")
            from molt import runtime_settings

            runtime_settings.update_settings(led, {"nova.enabled": True}, "admin")
        finally:
            led.close()

    def login(self, user="admin", pwd="admin123"):
        return self.client.post("/api/auth/login", json={"username": user, "password": pwd})

    def test_viewer_cannot_write(self):
        self.login("vw1", "secret1")
        self.assertEqual(self.client.get("/api/v1/workspaces").status_code, 200)
        self.assertEqual(self.client.post("/api/v1/workspaces/nova-a/start", json={}).status_code, 403)
        self.assertEqual(self.client.patch("/api/v1/workspaces/nova-a", json={"project_name": "x"}).status_code, 403)
        self.assertEqual(self.client.delete("/api/v1/workspaces/nova-a").status_code, 403)

    def test_operator_can_start_nova_but_not_host_or_delete(self):
        self.login("op1", "secret1")
        self.assertEqual(self.client.post("/api/v1/workspaces/nova-a/start", json={}).status_code, 200)
        self.assertEqual(self.client.post("/api/v1/workspaces/self/start", json={}).status_code, 403)
        self.assertEqual(self.client.delete("/api/v1/workspaces/nova-a").status_code, 403)

    def test_admin_full_matrix_and_detail(self):
        self.login()
        self.assertEqual(self.client.get("/api/v1/workspaces/nova-a/detail").status_code, 200)
        self.assertEqual(self.client.post("/api/v1/workspaces/nova-a/pause", json={}).status_code, 200)
        self.assertEqual(self.client.delete("/api/v1/workspaces/nova-a").status_code, 200)
        self.assertEqual(self.client.post("/api/v1/workspaces/self/pause", json={}).status_code, 200)


if __name__ == "__main__":
    unittest.main()
