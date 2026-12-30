"""Summary feed (/api/v1/summary) and console static-mount tests."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from molt import sandbox
from molt.config import Settings
from molt.ledger import Ledger
from molt.summary import API_SCHEMA_VERSION, PRODUCT_VERSION, collect_summary, dumps_body, etag_payload, summary_etag

try:  # optional dependency: httpx ships with the dashboard venv, not the bare interpreter
    from fastapi.testclient import TestClient  # type: ignore

    HAVE_TESTCLIENT = True
except Exception:  # pragma: no cover
    TestClient = None  # type: ignore
    HAVE_TESTCLIENT = False


def make_settings(tmp: str) -> Settings:
    root = Path(tmp)
    (root / "state").mkdir(parents=True, exist_ok=True)
    return Settings(
        repo_root=root,
        state_dir=root / "state",
        ledger_path=str(root / "state" / "ledger.sqlite"),
    )


def seed_ledger(settings: Settings) -> None:
    led = Ledger(settings.ledger_path)
    try:
        now = "2026-12-24T10:00:00+00:00"
        led.set_meta("active_version", "v2")
        led.set_meta("previous_version", "v1")
        led.conn.execute(
            "INSERT INTO requirements(req_id, title, status, created_at, updated_at) VALUES('REQ-1', 'first', 'deployed', ?, ?)",
            (now, now),
        )
        led.conn.execute(
            "INSERT INTO requirements(req_id, title, status, created_at, updated_at) VALUES('REQ-2', 'second', 'proposed', ?, ?)",
            (now, now),
        )
        led.conn.execute(
            "INSERT INTO tasks(requirement_id, title, status, created_at, updated_at) VALUES(1, 't', 'merged', ?, ?)",
            (now, now),
        )
        led.conn.execute("INSERT INTO knowledge(kind, content, created_at) VALUES('lesson', 'x', ?)", (now,))
        led.conn.commit()
        for index in range(10):
            led.audit("steward", f"action_{index}", f"task:{index}", {"index": index})
        for role in ("scout", "steward", "artisan"):
            sandbox.write_heartbeat(led, role, pid=os.getpid())
            sandbox.set_activity(led, role, f"{role} doing", detail="中文详情" * 20, phase="working")
    finally:
        led.close()


class SummaryPayloadTest(unittest.TestCase):
    def test_summary_shape_counts_roles_events_and_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            seed_ledger(settings)
            payload = collect_summary(settings, now=time.time())
            self.assertEqual(payload["schema_version"], API_SCHEMA_VERSION)
            self.assertEqual(payload["product_version"], PRODUCT_VERSION)
            self.assertTrue(payload["audit_valid"])
            self.assertEqual(payload["meta"]["active_version"], "v2")
            self.assertEqual(payload["meta"]["previous_version"], "v1")
            self.assertFalse(payload["meta"]["halted"])
            self.assertEqual(payload["counts"]["requirements"], {"deployed": 1, "proposed": 1})
            self.assertEqual(payload["counts"]["tasks"], {"merged": 1})
            self.assertEqual(payload["counts"]["knowledge"], 1)
            for role in ("scout", "steward", "artisan"):
                info = payload["roles"][role]
                self.assertTrue(info["online"])
                self.assertIn("activity", info)
                self.assertIn("doing", info["activity"])
            events = payload["recent_events"]
            self.assertEqual(len(events), 8)
            self.assertEqual(events[0]["action"], "action_9")
            self.assertNotIn("details_json", events[0])
            body = dumps_body(payload)
            self.assertLess(len(body.encode("utf-8")), 4096)
            etag = summary_etag(payload)
            self.assertTrue(etag.startswith('"') and etag.endswith('"'))
            self.assertEqual(etag, summary_etag(payload))
            # volatile fields (time, heartbeat age) must not change the ETag
            clone = json.loads(json.dumps(payload))
            clone["generated_at"] = "1999-01-01T00:00:00+00:00"
            clone["server_time"] = 1
            clone["roles"]["scout"]["heartbeat_age"] = 999.0
            clone["roles"]["scout"]["activity"]["age"] = 999.0
            self.assertEqual(summary_etag(clone), etag)
            self.assertNotIn("generated_at", etag_payload(payload))

    def test_halted_meta_and_etag_changes_with_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            led = Ledger(settings.ledger_path)
            before = summary_etag(collect_summary(settings))
            led.set_meta("molt_halted", "1")
            led.set_meta("molt_halt_reason", "idle")
            led.close()
            payload = collect_summary(settings)
            self.assertTrue(payload["meta"]["halted"])
            self.assertEqual(payload["meta"]["halt_reason"], "idle")
            self.assertNotEqual(before, summary_etag(payload))


@unittest.skipUnless(HAVE_TESTCLIENT, "fastapi TestClient (httpx) not installed")
class DashboardApiTest(unittest.TestCase):
    def _client(self, dashboard, settings):
        try:
            app = dashboard.create_app(settings)
        except TypeError as exc:  # fastapi/starlette version mismatch in some interpreters
            self.skipTest(f"dashboard runtime unavailable in this interpreter: {exc}")
        return TestClient(app)

    def test_api_endpoints_and_etag_304(self):
        from molt import dashboard

        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            seed_ledger(settings)
            out = Path(tmp) / "web" / "out"
            out.mkdir(parents=True, exist_ok=True)
            (out / "index.html").write_text("<html><body>MOLT_CONSOLE_SHELL</body></html>", encoding="utf-8")
            client = self._client(dashboard, settings)
            r = client.get("/api/v1/summary")
            self.assertEqual(r.status_code, 200)
            data = r.json()
            self.assertEqual(data["schema_version"], API_SCHEMA_VERSION)
            etag = r.headers.get("etag")
            self.assertTrue(etag)
            r2 = client.get("/api/v1/summary", headers={"If-None-Match": etag})
            self.assertEqual(r2.status_code, 304)
            self.assertEqual(client.get("/api/health").status_code, 200)
            ready = client.get("/api/ready")
            self.assertIn(ready.status_code, (200, 503))
            self.assertIn("ok", ready.json())
            self.assertEqual(client.get("/api/does-not-exist").status_code, 404)
            root = client.get("/")
            self.assertEqual(root.status_code, 200)
            self.assertIn("MOLT_CONSOLE_SHELL", root.text)
            state = client.get("/api/state")
            self.assertEqual(state.status_code, 404)
            self.assertEqual(state.json()["error"]["code"], "not_found")

    def test_missing_static_export_returns_503_console_not_built(self):
        from molt import dashboard

        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            seed_ledger(settings)
            client = self._client(dashboard, settings)
            root = client.get("/")
            self.assertEqual(root.status_code, 503)
            self.assertEqual(root.json()["error"]["code"], "console_not_built")
            deep = client.get("/requirements/REQ-1")
            self.assertEqual(deep.status_code, 503)
            self.assertEqual(deep.json()["error"]["code"], "console_not_built")

    def test_next_mode_serves_static_export_and_spa_fallback(self):
        from molt import dashboard

        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            seed_ledger(settings)
            out = Path(tmp) / "web" / "out"
            (out / "_next" / "static").mkdir(parents=True, exist_ok=True)
            (out / "index.html").write_text("<html><body>NEXT_CONSOLE_SHELL</body></html>", encoding="utf-8")
            (out / "_next" / "static" / "app.js").write_text("console.log('ok');", encoding="utf-8")
            # MOLT_UI=legacy was removed in F2-3: the static export is always served.
            with mock.patch.dict(os.environ, {"MOLT_UI": "legacy"}):
                client = self._client(dashboard, settings)
                root = client.get("/")
                self.assertEqual(root.status_code, 200)
                self.assertIn("NEXT_CONSOLE_SHELL", root.text)
                asset = client.get("/_next/static/app.js")
                self.assertEqual(asset.status_code, 200)
                self.assertIn("console.log", asset.text)
                deep = client.get("/requirements/REQ-1")
                self.assertEqual(deep.status_code, 200)
                self.assertIn("NEXT_CONSOLE_SHELL", deep.text)
                self.assertEqual(client.get("/api/v1/summary").status_code, 200)
                missing_api = client.get("/api/nope")
                self.assertEqual(missing_api.status_code, 404)
                self.assertEqual(missing_api.json()["error"]["code"], "not_found")
                self.assertEqual(client.get("/api/state").status_code, 404)


if __name__ == "__main__":
    unittest.main()
