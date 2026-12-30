"""Role detail / role log / llm-trace console endpoints (Phase A+B, 2026-12-29)."""

import time
import unittest
from pathlib import Path

from molt import api
from molt.config import Settings
from molt.ledger import Ledger

try:
    from fastapi.testclient import TestClient  # type: ignore

    HAVE_TESTCLIENT = True
except Exception:  # pragma: no cover
    TestClient = None  # type: ignore
    HAVE_TESTCLIENT = False


def make_settings(tmp: str) -> Settings:
    root = Path(tmp)
    (root / "state" / "logs").mkdir(parents=True, exist_ok=True)
    return Settings(
        repo_root=root,
        state_dir=root / "state",
        ledger_path=str(root / "state" / "ledger.sqlite"),
    )


def seed_world(settings: Settings) -> None:
    led = Ledger(settings.ledger_path)
    try:
        req_id = led.add_requirement(
            {
                "req_id": "REQ-R-1", "title": "角色页卡", "source": "manual", "source_url": "",
                "priority": "high", "status": "building", "md_path": "", "motivation": "m",
                "acceptance": ["a1", "a2"], "change_points": ["c1"], "node_id": "F-002",
            }
        )
        task_id = led.add_task(req_id, "任务标题", "brief")
        led.update_task(task_id, status="leased", assignee="artisan-777")
        led.audit("scout", "cycle_done", "scout:cycle", {"fetched": 20, "fresh": 3, "written": 1})
        led.audit("steward", "task_created", f"task:{task_id}", {"req_id": "REQ-R-1"})
        led.set_meta("scout_heartbeat", f"4242|{time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime())}")
        led.set_meta("scout_restarts", "3")
        led.set_meta("scout_idle_streak", "2")
        led.add_llm_trace({"role": "scout", "purpose": "planner", "tokens": 123, "elapsed_s": 4.5,
                           "preview_out": "draft json"})
        led.add_llm_trace({"role": "scout", "task_id": 77, "purpose": "planner", "tokens": 50})
        led.add_llm_trace({"role": "artisan", "task_id": task_id, "purpose": "candidate_diff",
                           "tokens": 3214, "elapsed_s": 214.2, "ok": False, "error": "boom"})
    finally:
        led.close()


class RoleApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(__import__("tempfile").TemporaryDirectory())
        self.settings = make_settings(self.tmp)
        seed_world(self.settings)

    def test_unknown_role_raises(self):
        for fn in (api.get_role_detail, api.get_role_log, api.get_role_trace):
            with self.subTest(fn=fn.__name__), self.assertRaises(api.NotFound):
                fn(self.settings, "hacker")

    def test_path_traversal_rejected(self):
        with self.assertRaises(api.NotFound):
            api.get_role_log(self.settings, "../../ledger")

    def test_detail_fields(self):
        out = api.get_role_detail(self.settings, "scout")
        self.assertEqual(out["pid"], 4242)
        self.assertTrue(out["online"])
        self.assertEqual(out["restarts"], 3)
        self.assertEqual(out["extras"]["idle_streak"], 2)
        self.assertFalse(out["extras"]["halted"])
        self.assertEqual(out["last_event"]["action"], "cycle_done")
        self.assertEqual(out["llm_today"]["calls"], 2)

    def test_detail_heartbeat_absent_offline(self):
        out = api.get_role_detail(self.settings, "steward")
        self.assertIsNone(out["pid"])
        self.assertFalse(out["online"])

    def test_role_log_tail_and_caps(self):
        log = Path(self.settings.repo_root) / "state" / "logs" / "scout.log"
        log.write_text("\n".join(f"line {i}" for i in range(500)), encoding="utf-8")
        out = api.get_role_log(self.settings, "scout", 10)
        self.assertEqual(out["shown"], 10)
        self.assertTrue(out["text"].endswith("line 499"))
        self.assertTrue(out["truncated"])
        clamped = api.get_role_log(self.settings, "scout", 999999)
        self.assertLessEqual(clamped["shown"], 1000)

    def test_role_log_missing_file(self):
        out = api.get_role_log(self.settings, "artisan")
        self.assertEqual(out["text"], "")
        self.assertEqual(out["size"], 0)
        self.assertFalse(out["truncated"])

    def test_list_tasks_role_filter(self):
        mine = api.list_tasks(self.settings, role="artisan")
        others = api.list_tasks(self.settings, role="scout")
        self.assertEqual(mine["total"], 1)
        self.assertEqual(others["total"], 0)

    def test_role_trace_merges_llm_and_system(self):
        out = api.get_role_trace(self.settings, "scout")
        kinds = {item["kind"] for item in out["items"]}
        self.assertIn("llm", kinds)
        self.assertIn("system", kinds)
        ts = [item["ts"] for item in out["items"]]
        self.assertEqual(ts, sorted(ts, reverse=True))

    def test_task_trace_scoped_by_task(self):
        led = Ledger(self.settings.ledger_path)
        try:
            task_id = led.rows("SELECT id FROM tasks LIMIT 1")[0]["id"]
        finally:
            led.close()
        out = api.get_task_trace(self.settings, task_id)
        self.assertEqual(out["requirement"]["req_id"], "REQ-R-1")
        self.assertEqual(out["task"]["status"], "leased")
        llm_rows = [i for i in out["items"] if i["kind"] == "llm"]
        self.assertEqual(len(llm_rows), 1)
        self.assertEqual(llm_rows[0]["purpose"], "candidate_diff")
        self.assertFalse(llm_rows[0]["ok"])
        self.assertEqual(llm_rows[0]["error"], "boom")

    def test_role_trace_task_filter_and_facet(self):
        full = api.get_role_trace(self.settings, "scout")
        self.assertIn({"id": 77, "calls": 1}, full["tasks"])
        self.assertTrue(any(i["task_id"] == 77 for i in full["items"]))
        scoped = api.get_role_trace(self.settings, "scout", task_id=77)
        self.assertEqual(scoped["tasks"], [{"id": 77, "calls": 1}])
        self.assertTrue(scoped["items"])
        for item in scoped["items"]:
            self.assertTrue(item["task_id"] == 77 or item["entity"] == "task:77")
        # scout's cycle_done entity (scout:cycle) must be filtered out
        self.assertFalse(any(i["kind"] == "system" and i["entity"] == "scout:cycle" for i in scoped["items"]))

    def test_task_trace_unknown_task(self):
        with self.assertRaises(api.NotFound):
            api.get_task_trace(self.settings, 99999)


@unittest.skipUnless(HAVE_TESTCLIENT, "fastapi TestClient (httpx) not installed")
class RoleRoutesTest(unittest.TestCase):
    def test_routes(self):
        import tempfile

        from molt import dashboard

        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            seed_world(settings)
            try:
                client = TestClient(dashboard.create_app(settings))
            except TypeError as exc:  # fastapi/starlette mismatch
                self.skipTest(str(exc))
            r = client.get("/api/v1/role", params={"name": "scout"})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["pid"], 4242)
            self.assertEqual(client.get("/api/v1/role", params={"name": "x"}).status_code, 404)
            trace = client.get("/api/v1/role/trace", params={"name": "scout"})
            self.assertEqual(trace.status_code, 200)
            self.assertTrue(any(i["kind"] == "llm" for i in trace.json()["items"]))
            log = client.get("/api/v1/role/log", params={"name": "scout", "lines": 5})
            self.assertEqual(log.status_code, 200)
            self.assertEqual(client.get("/api/v1/role/log", params={"name": "../x"}).status_code, 404)
            task = client.get("/api/v1/tasks?role=artisan").json()["items"][0]
            tr = client.get(f"/api/v1/tasks/{task['id']}/trace")
            self.assertEqual(tr.status_code, 200)
            self.assertEqual(client.get("/api/v1/tasks/99999/trace").status_code, 404)


if __name__ == "__main__":
    unittest.main()
