"""Read-only API payload builder tests (F1-1)."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from molt import api
from molt.config import Settings
from molt.ledger import Ledger

try:  # optional dependency: httpx ships with the dashboard venv, not the bare interpreter
    from fastapi.testclient import TestClient  # type: ignore

    HAVE_TESTCLIENT = True
except Exception:  # pragma: no cover
    TestClient = None  # type: ignore
    HAVE_TESTCLIENT = False


def make_settings(tmp: str) -> Settings:
    root = Path(tmp)
    (root / "state").mkdir(parents=True, exist_ok=True)
    (root / "requirements").mkdir(parents=True, exist_ok=True)
    (root / "features").mkdir(parents=True, exist_ok=True)
    (root / "seed").mkdir(parents=True, exist_ok=True)
    return Settings(
        repo_root=root,
        state_dir=root / "state",
        ledger_path=str(root / "state" / "ledger.sqlite"),
    )


def seed_world(settings: Settings) -> None:
    root = Path(settings.repo_root)
    md = root / "requirements" / "REQ-1-req.md"
    md.write_text("# REQ-1\n\n- [ ] acceptance one\n", encoding="utf-8")
    led = Ledger(settings.ledger_path)
    try:
        req_id = led.add_requirement(
            {
                "req_id": "REQ-1",
                "title": "First requirement",
                "source": "arxiv",
                "source_url": "https://example.org/1",
                "priority": "high",
                "status": "proposed",
                "md_path": str(md),
                "motivation": "because tests",
                "acceptance": ["a1", "a2"],
                "change_points": ["cp1"],
                "node_id": "F-001",
            }
        )
        led.add_requirement(
            {
                "req_id": "REQ-2",
                "title": "Second requirement",
                "source": "github",
                "priority": "low",
                "status": "deployed",
                "motivation": "other",
            }
        )
        task_id = led.add_task(req_id, "do the thing", "instructions body", status="merged")
        led.update_task(task_id, branch="auto/task-1", failure_class="", verdict="ok", result_summary="all green")
        artifact_dir = Path(settings.state_dir) / "artifacts" / f"task-{task_id}"
        artifact_dir.mkdir(parents=True, exist_ok=True)
        diff = artifact_dir / "diff.patch"
        diff.write_text("diff --git a/x b/x\n+hello\n", encoding="utf-8")
        logs = artifact_dir / "tests.log"
        logs.write_text("Ran 3 tests\nOK\n", encoding="utf-8")
        led.add_artifact(task_id, "diff", str(diff), "sha-diff", "commit msg")
        led.add_artifact(task_id, "tests", str(logs), "sha-tests", "tests output")
        outside = root / "secret.txt"
        outside.write_text("top secret", encoding="utf-8")
        led.add_artifact(task_id, "leak", str(outside), "sha-leak", "outside artifacts root")
        led.add_knowledge("lesson one", kind="lesson", refs="REQ-1")
        led.add_knowledge("deployment note", kind="deployment", refs="REQ-2")
        led.add_knowledge("second lesson", kind="lesson")
        led.audit("steward", "review_ok", f"task:{task_id}", {"task_id": task_id})
        led.audit("scout", "cycle_done", "scout:cycle", {"fetched": 10, "fresh": 2, "written": 1, "llm_called": True, "per_source": {"arxiv": {"count": 6, "errors": 0}, "github": {"count": 4, "errors": 1}}})
        led.audit("scout", "cycle_failed", "scout:cycle", {"error": "boom"})
        led.audit("anchor", "deploy_ok", "version:v2", {"previous": "v1"})
        led.mark_seen(["ext-1", "ext-2", "ext-3"])
        led.set_meta("active_version", "v2")
        led.set_meta("previous_version", "v1")
    finally:
        led.close()
    (root / "state" / "world_cursors.json").write_text(json.dumps({'all:"self-evolving"': "2026-12-23T00:00:00+00:00"}), encoding="utf-8")
    (root / "features" / "F-001-test.md").write_text(
        "id: F-001\ntitle: Test feature\nstatus: building\nparent:\ndeps: F-000\n\n## 验收标准\n\n- [ ] does a thing\n",
        encoding="utf-8",
    )
    (root / "seed" / "SEED.md").write_text(
        "mode: self\nworkspace: .\nupdated: 2026-12-24\n\n## 目标\n\nBuild a self-evolving system.\n\n## 成功标准\n\n- works\n- safe\n\n## 红线\n\n- no secrets\n",
        encoding="utf-8",
    )
    for name, mtime in (("v1", 1_700_000_000), ("v2", 1_700_100_000)):
        src = root / "state" / "versions" / name / "src" / "molt"
        src.mkdir(parents=True, exist_ok=True)
        (src / "__init__.py").write_text("", encoding="utf-8")
        os.utime(root / "state" / "versions" / name, (mtime, mtime))


class RequirementsApiTest(unittest.TestCase):
    def test_list_filters_pagination_and_detail(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            seed_world(settings)
            listing = api.list_requirements(settings)
            self.assertEqual(listing["schema_version"], 1)
            self.assertEqual(listing["total"], 2)
            self.assertEqual([item["req_id"] for item in listing["items"]], ["REQ-2", "REQ-1"])
            self.assertEqual(sorted((s["status"], s["count"]) for s in listing["statuses"]), [("deployed", 1), ("proposed", 1)])

            filtered = api.list_requirements(settings, status="proposed", priority="high")
            self.assertEqual([item["req_id"] for item in filtered["items"]], ["REQ-1"])
            self.assertEqual(filtered["items"][0]["acceptance_count"], 2)
            self.assertEqual(filtered["items"][0]["change_points_count"], 1)
            searched = api.list_requirements(settings, q="Second")
            self.assertEqual([item["req_id"] for item in searched["items"]], ["REQ-2"])
            by_node = api.list_requirements(settings, node="F-001")
            self.assertEqual(by_node["total"], 1)
            page = api.list_requirements(settings, limit=1, offset=1)
            self.assertEqual(page["total"], 2)
            self.assertEqual([item["req_id"] for item in page["items"]], ["REQ-1"])

            detail = api.get_requirement(settings, "REQ-1")
            self.assertEqual(detail["requirement"]["title"], "First requirement")
            self.assertEqual(detail["requirement"]["acceptance"], ["a1", "a2"])
            self.assertIn("# REQ-1", detail["markdown"])
            self.assertEqual(len(detail["tasks"]), 1)
            self.assertEqual(detail["tasks"][0]["branch"], "auto/task-1")
            with self.assertRaises(api.NotFound):
                api.get_requirement(settings, "REQ-missing")


class TasksApiTest(unittest.TestCase):
    def test_task_list_detail_and_artifact_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            seed_world(settings)
            listing = api.list_tasks(settings, status="merged")
            self.assertEqual(listing["total"], 1)
            item = listing["items"][0]
            self.assertEqual(item["req_id"], "REQ-1")
            self.assertEqual(item["artifact_count"], 3)
            self.assertEqual(item["result_summary"], "all green")
            self.assertEqual(api.list_tasks(settings, req_id="REQ-2")["total"], 0)

            task_id = item["id"]
            detail = api.get_task(settings, task_id)
            self.assertEqual(detail["task"]["status"], "merged")
            self.assertEqual(detail["requirement"]["req_id"], "REQ-1")
            self.assertEqual(detail["requirement"]["title"], "First requirement")
            names = {artifact["name"] for artifact in detail["artifacts"]}
            self.assertEqual(names, {"diff.patch", "tests.log", "secret.txt"})
            self.assertTrue(all(event["entity"] == f"task:{task_id}" for event in detail["events"] if event["entity"].startswith("task:")))

            diff = api.read_artifact(settings, task_id, "diff.patch")
            self.assertIn("+hello", diff["content"])
            self.assertEqual(diff["kind"], "diff")
            self.assertFalse(diff["truncated"])
            # path outside state/artifacts is refused even when recorded in the ledger
            with self.assertRaises(api.NotFound):
                api.read_artifact(settings, task_id, "secret.txt")
            with self.assertRaises(api.NotFound):
                api.read_artifact(settings, task_id, "missing.log")
            with self.assertRaises(api.NotFound):
                api.read_artifact(settings, task_id, "../task-1/tests.log")
            with self.assertRaises(api.NotFound):
                api.get_task(settings, 9999)


class EventsApiTest(unittest.TestCase):
    def test_cursor_paging_and_filters(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            seed_world(settings)
            first = api.list_events(settings, limit=2)
            self.assertEqual(len(first["items"]), 2)
            self.assertTrue(first["has_more"])
            ids = [event["id"] for event in first["items"]]
            self.assertEqual(ids, sorted(ids, reverse=True))
            older = api.list_events(settings, limit=2, before_id=first["next_before_id"])
            self.assertEqual(len(older["items"]), 2)
            self.assertLess(older["items"][0]["id"], first["next_before_id"])
            self.assertTrue(all(e["id"] < first["next_before_id"] for e in older["items"]))
            newer = api.list_events(settings, after_id=first["items"][0]["id"])
            self.assertEqual(newer["items"], [])
            self.assertEqual(newer["latest_id"], first["latest_id"])
            all_newer = api.list_events(settings, after_id=ids[-1], limit=10)
            self.assertEqual([event["id"] for event in all_newer["items"]], [first["items"][0]["id"]])
            self.assertFalse(all_newer["has_more"])
            by_actor = api.list_events(settings, actor="scout")
            self.assertTrue(by_actor["items"])
            self.assertTrue(all(event["actor"] == "scout" for event in by_actor["items"]))
            by_action = api.list_events(settings, action="deploy_ok")
            self.assertEqual(len(by_action["items"]), 1)
            by_entity = api.list_events(settings, entity="task:")
            self.assertTrue(all(event["entity"].startswith("task:") for event in by_entity["items"]))
            self.assertIn("details", by_action["items"][0])
            self.assertIn("review_ok", json.dumps(by_action["items"]) + json.dumps(by_entity["items"]))


class MiscApiTest(unittest.TestCase):
    def test_features_seed_versions_knowledge_and_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            seed_world(settings)
            features = api.get_features(settings)
            node = next(item for item in features["items"] if item["id"] == "F-001")
            self.assertEqual(node["title"], "Test feature")
            self.assertEqual(node["status"], "building")
            self.assertIn("REQ-1", node["requirements"])

            seed = api.get_seed(settings)
            self.assertTrue(seed["present"])
            self.assertIn("self-evolving", seed["goal"])
            self.assertEqual(seed["success_criteria"], ["works", "safe"])
            self.assertEqual(seed["red_lines"], ["no secrets"])
            self.assertEqual(seed["version"], 1)
            self.assertEqual(len(seed["versions"]), 1)
            self.assertEqual(len(seed["sha256"]), 16)

            versions = api.list_versions(settings)
            self.assertEqual(versions["meta"]["active_version"], "v2")
            self.assertEqual([v["name"] for v in versions["items"]], ["v2", "v1"])
            self.assertTrue(versions["items"][0]["active"])
            self.assertTrue(versions["items"][0]["has_src"])
            self.assertTrue(versions["items"][1]["previous"])
            self.assertFalse(versions["items"][1]["active"])

            knowledge = api.list_knowledge(settings)
            self.assertEqual(knowledge["total"], 3)
            kinds = {item["kind"]: item["count"] for item in knowledge["kinds"]}
            self.assertEqual(kinds, {"lesson": 2, "deployment": 1})
            lessons = api.list_knowledge(settings, kind="lesson", limit=1, offset=0)
            self.assertEqual(lessons["total"], 2)
            self.assertEqual(len(lessons["items"]), 1)
            self.assertEqual(lessons["items"][0]["kind"], "lesson")

            ops = api.get_ops(settings)
            self.assertEqual(ops["schema_version"], 1)
            self.assertEqual(ops["product_version"], "1.6.1")
            names = {check["name"] for check in ops["checks"]}
            self.assertIn("ledger_audit", names)
            self.assertIn("active_snapshot", names)
            self.assertEqual(ops["ready"], not ops["failed"])
            self.assertTrue(all(name in names for name in ops["failed"]))

            seed_led = Ledger(settings.ledger_path)
            seed_led.audit(
                "planner",
                "injection_suspicious",
                "planner:items",
                {
                    "count": 1,
                    "items": [{"idx": 2, "source": "github"}],
                    "patterns": ["en_ignore_previous"],
                },
            )
            seed_led.close()
            sources = api.get_sources(settings)
            stats = {item["name"]: item for item in sources["sources"]}
            self.assertEqual(stats["arxiv"]["count"], 6)
            self.assertEqual(stats["github"]["errors"], 1)
            self.assertEqual(sources["seen_count"], 3)
            self.assertIn("all:\"self-evolving\"", sources["cursors"])
            self.assertEqual(sources["cycles"][0]["action"], "cycle_failed")
            self.assertEqual(sources["cycles"][0]["error"], "boom")
            self.assertTrue(any(cycle["action"] == "cycle_done" and cycle["fetched"] == 10 for cycle in sources["cycles"]))
            self.assertTrue(sources["injection_scan_enabled"])
            self.assertEqual(len(sources["injection_events"]), 1)
            injection_event = sources["injection_events"][0]
            self.assertEqual(injection_event["entity"], "planner:items")
            self.assertEqual(injection_event["count"], 1)
            self.assertEqual(injection_event["items"], [{"idx": 2, "source": "github"}])
            self.assertEqual(injection_event["patterns"], ["en_ignore_previous"])


@unittest.skipUnless(HAVE_TESTCLIENT, "fastapi TestClient (httpx) not installed")
class ApiRoutesTest(unittest.TestCase):
    def test_routes_and_not_found_shape(self):
        from molt import dashboard

        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            seed_world(settings)
            try:
                client = TestClient(dashboard.create_app(settings))
            except TypeError as exc:  # fastapi/starlette mismatch
                self.skipTest(str(exc))
            r = client.get("/api/v1/requirements?status=proposed")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["total"], 1)
            self.assertEqual(client.get("/api/state").status_code, 404)
            detail = client.get("/api/v1/requirements/REQ-1")
            self.assertEqual(detail.status_code, 200)
            missing = client.get("/api/v1/requirements/REQ-nope")
            self.assertEqual(missing.status_code, 404)
            self.assertEqual(missing.json()["error"]["code"], "not_found")
            listing = client.get("/api/v1/tasks?status=merged").json()
            task_id = listing["items"][0]["id"]
            self.assertEqual(client.get(f"/api/v1/tasks/{task_id}").status_code, 200)
            self.assertEqual(client.get(f"/api/v1/tasks/{task_id}/artifacts/diff.patch").status_code, 200)
            self.assertEqual(client.get(f"/api/v1/tasks/{task_id}/artifacts/nope").status_code, 404)
            self.assertEqual(client.get("/api/v1/events?limit=2").status_code, 200)
            for path in ("/api/v1/features", "/api/v1/seed", "/api/v1/versions", "/api/v1/knowledge", "/api/v1/ops", "/api/v1/sources"):
                response = client.get(path)
                self.assertEqual(response.status_code, 200, path)
                self.assertEqual(response.json()["schema_version"], 1, path)


if __name__ == "__main__":
    unittest.main()
