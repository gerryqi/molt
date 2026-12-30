"""B-08 internal eval prefixes and recursion exclusion across Scout/Planner/Steward/experience."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from molt import internal_tasks, planner, scout, steward
from molt.config import Settings
from molt.ledger import Ledger


class _NeverCalledClient:
    def __init__(self):
        self.calls = 0

    def complete_json(self, *args, **kwargs):
        self.calls += 1
        return {"requirements": [], "steps": []}

    def snapshot(self):
        return {}


class _DraftClient:
    def complete_json(self, *args, **kwargs):
        return {
            "requirements": [
                {
                    "title": "rsi-eval-benchmark harness",
                    "source": "arxiv",
                    "source_url": "https://example.invalid/x",
                    "priority": "medium",
                    "node_id": "F-002",
                    "motivation": "internal eval card",
                    "acceptance": ["a1", "a2"],
                    "change_points": ["src/molt/planner.py"],
                }
            ]
        }

    def snapshot(self):
        return {}


class InternalPrefixTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "state").mkdir()
        self.settings = Settings(
            repo_root=self.root,
            state_dir=self.root / "state",
            ledger_path=str(self.root / "state" / "ledger.sqlite"),
            requirements_dir=self.root / "requirements",
            llm_budget_max=5,
            llm_api_key="test",
        )
        self.settings.requirements_dir.mkdir(parents=True, exist_ok=True)
        self.led = Ledger(self.settings.ledger_path)
        self.addCleanup(self.led.close)

    def test_prefix_helpers(self):
        for value in ("rsi-eval-1", "evolution-eval-2", "v-rsi-eval-tag", "RSI-EVAL-x"):
            self.assertTrue(internal_tasks.is_internal(value), value)
        for value in ("REQ-20261224-1", "eval-1", "", None):
            self.assertFalse(internal_tasks.is_internal(value), value)
        self.assertTrue(internal_tasks.is_internal_item({"external_id": "rsi-eval-1"}))
        self.assertTrue(internal_tasks.is_internal_item({"url": "https://example.invalid/evolution-eval-9"}))
        self.assertFalse(internal_tasks.is_internal_item({"url": "https://example.invalid/ok"}))
        self.assertEqual(
            [row["req_id"] for row in internal_tasks.filter_external_requirements(
                [{"req_id": "REQ-OK"}, {"req_id": "rsi-eval-1"}, {"req_id": "evolution-eval-2"}]
            )],
            ["REQ-OK"],
        )

    def test_scout_skips_internal_items_without_llm_call(self):
        item = {
            "external_id": "rsi-eval-bench-1",
            "source": "arxiv",
            "title": "internal eval benchmark",
            "url": "https://example.invalid/rsi-eval-bench-1",
            "summary": "internal",
            "published": "2026-01-01",
        }
        client = _NeverCalledClient()
        with mock.patch.object(scout.seed, "load_seed", return_value={"mode": "test"}), mock.patch.object(
            scout.seed, "ensure_seed_version", return_value=1
        ), mock.patch.object(scout.features, "sync", return_value=[]), mock.patch.object(
            scout.features, "tree_text", return_value=""
        ), mock.patch.object(scout.sandbox, "set_activity"):
            summary = scout.run_cycle(
                self.settings, ledger=self.led, client=client, collect=lambda s, log: [dict(item)]
            )
        self.assertEqual(summary["fresh"], 0)
        self.assertEqual(client.calls, 0)
        self.assertEqual(self.led.rows("SELECT COUNT(*) AS n FROM requirements")[0]["n"], 0)
        done = self.led.rows("SELECT details_json FROM events WHERE action = 'cycle_done'")[0]
        self.assertIn('"written": 0', done["details_json"])
        self.assertEqual(self.led.rows("SELECT COUNT(*) AS n FROM proposals")[0]["n"], 0)

    def test_planner_rejects_internal_draft(self):
        items = [{"url": "https://example.invalid/x", "source": "arxiv", "title": "t", "summary": "s"}]
        result = planner.generate_requirements(items, _DraftClient(), ledger=self.led)
        self.assertEqual(result, [])
        self.assertIn("internal_prefix", planner.LAST_REJECTED[-1]["reasons"])

    def test_steward_queue_skips_internal_requirements_and_tasks(self):
        now = "2026-12-24T10:00:00+00:00"
        self.led.conn.execute(
            "INSERT INTO requirements(req_id, title, source, status, priority, created_at, updated_at)"
            " VALUES('rsi-eval-1', 'eval req', 'rsi-eval', 'proposed', 'high', ?, ?)",
            (now, now),
        )
        self.led.conn.execute(
            "INSERT INTO requirements(req_id, title, source, status, priority, created_at, updated_at)"
            " VALUES('REQ-EXT-1', 'external req', 'arxiv', 'proposed', 'medium', ?, ?)",
            (now, now),
        )
        self.led.conn.execute(
            "INSERT INTO tasks(requirement_id, title, status, created_at, updated_at)"
            " VALUES(1, 'eval task', 'done', ?, ?)",
            (now, now),
        )
        self.led.conn.commit()
        picked = steward.pick_next_requirement(self.led)
        self.assertEqual(picked["req_id"], "REQ-EXT-1")
        client = _NeverCalledClient()
        with mock.patch.object(steward.sandbox, "write_heartbeat"), mock.patch.object(
            steward.sandbox, "set_activity"
        ), mock.patch.object(steward, "review_task", side_effect=AssertionError("review must be skipped")):
            outcome = steward.tick(self.settings, self.root, self.led, client, lambda _m: None)
        self.assertNotEqual(outcome.get("action"), "reviewed")
        task = self.led.rows("SELECT status, result_summary FROM tasks WHERE id = 1")[0]
        self.assertEqual(task["status"], "cancelled")
        self.assertIn("internal eval task skipped", task["result_summary"])
        skipped = [e for e in self.led.rows("SELECT action FROM events") if e["action"] == "internal_task_skipped"]
        self.assertEqual(len(skipped), 1)
        self.assertEqual(self.led.rows("SELECT COUNT(*) AS n FROM knowledge")[0]["n"], 0)

    def test_internal_knowledge_writes_are_skipped(self):
        steward._add_knowledge(self.led, "internal eval lesson", kind="lesson", refs="rsi-eval-1")
        self.assertEqual(self.led.rows("SELECT COUNT(*) AS n FROM knowledge")[0]["n"], 0)
        self.assertEqual(self.led.rows("SELECT COUNT(*) AS n FROM knowledge_conflicts")[0]["n"], 0)


if __name__ == "__main__":
    unittest.main()
