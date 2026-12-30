"""1.1.0 console features: auth/users/menus, seed editing + steward review, chat, loop control,
version release times and rollback requests.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from molt import auth, console_actions, sandbox
from molt.config import Settings
from molt.ledger import Ledger

try:
    from fastapi.testclient import TestClient

    from molt import dashboard

    HAVE_TESTCLIENT = True
except Exception:  # pragma: no cover - depends on interpreter venv
    TestClient = None  # type: ignore[assignment]
    HAVE_TESTCLIENT = False

SEED_V1 = "# Seed\nmode: self\n## 目标\n旧目标\n## 成功标准\n- 验收 A\n## 红线\n- 红线 A\n"
SEED_V2 = "# Seed\nmode: self\n## 目标\n新目标 RSI\n## 成功标准\n- 验收 A\n## 红线\n- 红线 A\n"


def make_settings(root: Path) -> Settings:
    (root / "seed").mkdir(parents=True, exist_ok=True)
    (root / "seed" / "SEED.md").write_text(SEED_V1, encoding="utf-8")
    (root / "requirements").mkdir(exist_ok=True)
    return Settings(
        repo_root=root,
        state_dir=root / "state",
        ledger_path=str(root / "state" / "ledger.sqlite"),
        requirements_dir=root / "requirements",
        llm_api_key="",
    )


class AuthUnitTest(unittest.TestCase):
    def test_password_hash_salts_and_verification(self):
        first = auth.hash_password("secret123")
        second = auth.hash_password("secret123")
        self.assertNotEqual(first, second)
        self.assertTrue(auth.verify_password("secret123", first))
        self.assertFalse(auth.verify_password("wrong", first))
        self.assertFalse(auth.verify_password("secret123", "broken"))

    def test_defaults_admin_menus_and_crud_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            led = Ledger(str(Path(tmp) / "ledger.sqlite"))
            try:
                auth.ensure_defaults(led)
                admin = auth.authenticate(led, "admin", "admin123")
                self.assertIsNotNone(admin)
                self.assertEqual(admin["role"], "admin")
                menus = auth.list_menus(led)
                self.assertEqual(
                    [m["key"] for m in menus][:10],
                    ["workshop", "events", "settings", "ops"],
                )
                token = auth.create_session(led, "admin")
                self.assertEqual(auth.get_session_user(led, token)["username"], "admin")
                auth.delete_session(led, token)
                self.assertIsNone(auth.get_session_user(led, token))
                user = auth.create_user(led, "op1", "secret1", "operator", "Op One")
                self.assertEqual(user["role"], "operator")
                updated = auth.update_user(led, user["id"], role="viewer", display_name="Viewer One")
                self.assertEqual(updated["role"], "viewer")
                self.assertTrue(auth.delete_user(led, user["id"]))
                with self.assertRaises(ValueError):
                    auth.delete_user(led, admin["id"])
                with self.assertRaises(ValueError):
                    auth.create_user(led, "x", "123", "operator")
                menu = auth.create_menu(led, key="extra", route="/extra", label_zh="额外", label_en="Extra", sort_order=99)
                self.assertEqual(auth.update_menu(led, menu["id"], sort_order=5)["sort_order"], 5)
                self.assertTrue(auth.delete_menu(led, menu["id"]))
            finally:
                led.close()


class ConsoleActionsTest(unittest.TestCase):
    def test_seed_save_reviews_card_and_creates_task(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(Path(tmp))
            first = console_actions.save_seed(settings, SEED_V2, username="admin")
            self.assertTrue(first["ok"])
            self.assertEqual(first["seed_version"], 1)
            self.assertEqual(first["card"]["action"], "created")
            self.assertIsNotNone(first["task"])
            self.assertEqual(first["task"]["status"], "queued")
            second = console_actions.save_seed(settings, SEED_V2 + "\n## 首批功能点\n- F-100 新能力\n", username="admin")
            self.assertEqual(second["card"]["action"], "updated")
            self.assertIsNone(second["task"])
            led = Ledger(settings.ledger_path)
            try:
                self.assertEqual(led.rows("SELECT COUNT(*) AS n FROM requirements")[0]["n"], 1)
                actions = [row["action"] for row in led.rows("SELECT action FROM events ORDER BY id")]
                self.assertIn("seed_updated", actions)
                self.assertIn("seed_reviewed", actions)
                self.assertIn("task_created", actions)
                self.assertTrue(led.verify_audit())
            finally:
                led.close()
            with self.assertRaises(console_actions.ActionError):
                console_actions.save_seed(settings, "short", username="admin")

    def test_chat_control_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(Path(tmp))
            chat = console_actions.chat_with_steward(
                settings, "请增加一个统计卡片", username="admin", create_requirement=True
            )
            self.assertTrue(chat["req_id"].startswith("REQ-"))
            self.assertEqual(len(console_actions.get_chat(settings)["messages"]), 2)
            stop = console_actions.control_loop(settings, "stop", username="admin")
            self.assertTrue(stop["halted"])
            led = Ledger(settings.ledger_path)
            self.assertEqual(led.get_meta("molt_halted", ""), "1")
            self.assertEqual(led.get_meta("molt_halt_reason", ""), "operator_stop")
            led.close()
            start = console_actions.control_loop(settings, "start", username="admin")
            self.assertFalse(start["halted"])
            target = sandbox.version_src(settings.repo_root, "v-old")
            (target / "molt").mkdir(parents=True, exist_ok=True)
            (target / "molt" / "__init__.py").write_text("__version__ = '0.0.1'\n", encoding="utf-8")
            led = Ledger(settings.ledger_path)
            led.set_meta("active_version", "v-new")
            led.audit("anchor", "deploy_ok", "version:v-old", {})
            led.audit("anchor", "deploy_ok", "version:v-new", {})
            led.close()
            rollback = console_actions.request_rollback(settings, "v-old", username="admin")
            self.assertEqual(rollback["pending_version"], "v-old")
            with self.assertRaises(console_actions.ActionError):
                console_actions.request_rollback(settings, "../escape", username="admin")
            with self.assertRaises(console_actions.ActionError):
                console_actions.request_rollback(settings, "v-new", username="admin")


@unittest.skipUnless(HAVE_TESTCLIENT, "fastapi TestClient (httpx) not installed")
class ConsoleHttpTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "web" / "out").mkdir(parents=True)
        (self.root / "web" / "out" / "index.html").write_text("<html>CONSOLE</html>", encoding="utf-8")
        self.settings = make_settings(self.root)
        try:
            self.client = TestClient(dashboard.create_app(self.settings))
        except TypeError as exc:  # fastapi/starlette mismatch in the system interpreter
            self._tmp.cleanup()
            self.skipTest(f"dashboard runtime unavailable in this interpreter: {exc}")

    def tearDown(self):
        self.client.close()
        self._tmp.cleanup()

    def login(self, username: str = "admin", password: str = "admin123"):
        return self.client.post("/api/auth/login", json={"username": username, "password": password})

    def test_auth_gate_login_menus_and_admin_management(self):
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.client.post("/api/v1/control", json={"action": "stop"}).status_code, 401)
        self.assertEqual(self.login("admin", "wrong").status_code, 401)
        res = self.login()
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["user"]["username"], "admin")
        self.assertEqual([m["key"] for m in data["menus"]][:10], [m[0] for m in auth.DEFAULT_MENUS][:10])
        me = self.client.get("/api/auth/me")
        self.assertEqual(me.status_code, 200)
        created = self.client.post(
            "/api/v1/admin/users", json={"username": "op1", "password": "secret1", "role": "operator"}
        )
        self.assertEqual(created.status_code, 200)
        self.assertEqual(len(self.client.get("/api/v1/admin/users").json()["items"]), 2)
        # operator can write, but cannot manage users
        self.client.post("/api/auth/logout")
        op = self.login("op1", "secret1")
        self.assertEqual(op.status_code, 200)
        self.assertEqual(self.client.post("/api/v1/control", json={"action": "stop"}).status_code, 403)
        self.assertEqual(self.client.get("/api/v1/admin/users").status_code, 403)
        # change password invalidates old credentials and keeps the session
        self.assertEqual(
            self.client.post("/api/auth/password", json={"old_password": "bad", "new_password": "secret2"}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/api/auth/password", json={"old_password": "secret1", "new_password": "secret2"}).status_code,
            200,
        )
        self.client.post("/api/auth/logout")
        self.assertEqual(self.login("op1", "secret1").status_code, 401)
        self.assertEqual(self.login("op1", "secret2").status_code, 200)

    def test_console_write_endpoints_and_versions(self):
        self.assertEqual(self.login().status_code, 200)
        seed_res = self.client.post("/api/v1/seed", json={"content": SEED_V2})
        self.assertEqual(seed_res.status_code, 200, seed_res.text)
        self.assertEqual(seed_res.json()["card"]["action"], "created")
        self.assertIsNotNone(seed_res.json()["task"])
        chat_res = self.client.post("/api/v1/chat", json={"content": "请增加导出按钮", "create_requirement": True})
        self.assertEqual(chat_res.status_code, 200)
        self.assertIn("REQ-", chat_res.json()["req_id"])
        self.assertEqual(len(self.client.get("/api/v1/chat").json()["messages"]), 2)
        self.assertEqual(self.client.post("/api/v1/control", json={"action": "start"}).status_code, 200)
        seed_get = self.client.get("/api/v1/seed").json()
        self.assertIn("新目标 RSI", seed_get["content"])

        versions_root = sandbox.versions_root(self.settings.repo_root)
        for name in ("v-new", "v-old"):
            src = versions_root / name / "src" / "molt"
            src.mkdir(parents=True, exist_ok=True)
            (src / "__init__.py").write_text("__version__ = '0'\n", encoding="utf-8")
        led = Ledger(self.settings.ledger_path)
        led.set_meta("active_version", "v-new")
        led.audit("anchor", "deploy_ok", "version:v-old", {})
        led.audit("anchor", "deploy_ok", "version:v-new", {})
        led.close()
        versions = self.client.get("/api/v1/versions").json()
        by_name = {item["name"]: item for item in versions["items"]}
        self.assertTrue(by_name["v-old"]["released_at"])
        self.assertTrue(by_name["v-new"]["released_at"])
        rollback = self.client.post("/api/v1/versions/rollback", json={"version": "v-old"})
        self.assertEqual(rollback.status_code, 200, rollback.text)
        self.assertEqual(rollback.json()["pending_version"], "v-old")
        self.assertEqual(
            self.client.post("/api/v1/versions/rollback", json={"version": "v-new"}).status_code, 400
        )

    def test_unauthenticated_write_rejected_and_validation(self):
        self.assertEqual(self.client.post("/api/v1/seed", json={"content": SEED_V2}).status_code, 401)
        self.assertEqual(self.client.post("/api/v1/chat", json={"content": "hi"}).status_code, 401)
        self.assertEqual(self.client.post("/api/v1/versions/rollback", json={"version": "v-x"}).status_code, 401)
        self.login()
        self.assertEqual(self.client.post("/api/v1/chat", json={"content": ""}).status_code, 400)
        self.assertEqual(self.client.post("/api/v1/control", json={"action": "bogus"}).status_code, 400)
        self.assertEqual(self.client.post("/api/v1/seed", json={"content": "tiny"}).status_code, 400)
        self.assertEqual(self.client.post("/api/v1/admin/users", json={"username": "a", "password": "1"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
