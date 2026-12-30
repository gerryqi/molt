"""Offline tests for Scout + Ledger (self snapshot -> world -> LLM -> requirement md + ledger row)."""

import tempfile
import unittest
from pathlib import Path

from molt import ledger, planner, scout
from molt.config import Settings


ITEMS = [
    {
        "external_id": "http://arxiv.org/abs/2507.19457v1",
        "source": "arxiv",
        "title": "Self-evolving agents survey",
        "url": "http://arxiv.org/abs/2507.19457v1",
        "summary": "A survey of agents that improve their own prompts and code.",
        "published": "2026-12-20T00:00:00Z",
    },
    {
        "external_id": "github:SWE-agent/SWE-agent#v1.1.0",
        "source": "github",
        "title": "SWE-agent/SWE-agent release v1.1.0",
        "url": "https://github.com/SWE-agent/SWE-agent/releases/tag/v1.1.0",
        "summary": "Automatic issue resolving agent release.",
        "published": "2026-12-19T00:00:00Z",
    },
]


class FakeClient:
    def __init__(self, drafts):
        self.drafts = drafts
        self.calls = 0
        self.last_user = ""

    def complete_json(self, system, user, **kwargs):
        self.calls += 1
        self.last_user = user
        assert "自我迭代" in system
        return {"requirements": self.drafts}

    def snapshot(self):
        return {"calls": self.calls, "total_tokens": 0}


def make_settings(base: Path) -> Settings:
    return Settings(
        llm_api_key="test",
        requirements_dir=base / "requirements",
        state_dir=base / "state",
        ledger_path=str(base / "state" / "ledger.sqlite"),
    )


class TestScout(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.settings = make_settings(self.base)

    def tearDown(self):
        self.tmp.cleanup()

    def test_cycle_writes_requirement_and_ledger_row_with_self_snapshot(self):
        drafts = [
            {
                "title": "Add reflection-based self-improvement loop",
                "source": "arxiv",
                "source_url": ITEMS[0]["url"],
                "motivation": "Survey shows reflective self-improvement beats one-shot edits.",
                "acceptance": ["A failing test produces a written reflection card", "Second attempt improves score"],
                "change_points": ["planner", "benchmark"],
                "priority": "high",
            },
            {
                "title": "Ungrounded requirement with unknown url",
                "source": "arxiv",
                "source_url": "https://example.org/not-in-items",
                "motivation": "should be dropped",
                "acceptance": ["a", "b"],
                "change_points": [],
                "priority": "low",
            },
        ]
        client = FakeClient(drafts)
        summary = scout.run_cycle(self.settings, client=client, collect=lambda settings, log: list(ITEMS))
        self.assertEqual(summary["fetched"], 2)
        self.assertEqual(summary["fresh"], 2)
        self.assertEqual(len(summary["written"]), 1)
        self.assertIn("SELF SNAPSHOT", client.last_user)

        md = Path(summary["written"][0]).read_text(encoding="utf-8")
        self.assertIn("# REQ-", md)
        self.assertIn("Add reflection-based self-improvement loop", md)
        self.assertIn("- [ ] A failing test produces a written reflection card", md)

        led = ledger.Ledger(self.settings.ledger_path)
        try:
            reqs = led.list_requirements()
            self.assertEqual(len(reqs), 1)
            self.assertEqual(reqs[0]["status"], "proposed")
            self.assertEqual(reqs[0]["priority"], "high")
            self.assertEqual(reqs[0]["source_url"], ITEMS[0]["url"])
            self.assertEqual(len(reqs[0]["acceptance"]), 2)
            self.assertTrue(led.is_seen(ITEMS[0]["external_id"]))
            self.assertTrue(led.is_seen(ITEMS[1]["external_id"]))
            self.assertTrue(led.verify_audit())
            snapshot = led.self_snapshot()
            self.assertEqual(snapshot["requirement_counts"].get("proposed"), 1)
        finally:
            led.close()

        # second cycle: nothing fresh -> no LLM call, no new files
        second = scout.run_cycle(self.settings, client=client, collect=lambda settings, log: list(ITEMS))
        self.assertEqual(second["fresh"], 0)
        self.assertEqual(second["written"], [])
        self.assertEqual(client.calls, 1)

    def test_format_snapshot_contains_versions_and_recent(self):
        led = ledger.Ledger(self.settings.ledger_path)
        try:
            led.set_meta("active_version", "v1")
            led.add_requirement(
                {
                    "req_id": "REQ-20260101-0000-1",
                    "title": "T1",
                    "source": "arxiv",
                    "source_url": "u",
                    "priority": "high",
                    "status": "blocked",
                    "acceptance": ["a", "b"],
                }
            )
            led.add_knowledge("hidden tests caught a test-gaming patch")
            text = ledger.format_snapshot(led.self_snapshot())
            self.assertIn("active_version: v1", text)
            self.assertIn("REQ-20260101-0000-1", text)
            self.assertIn("recent_rejections", text)
            self.assertIn("hidden tests caught", text)
        finally:
            led.close()

    def test_render_markdown_fields(self):
        md = planner.render_markdown(
            {
                "title": "T",
                "source": "github",
                "source_url": "https://github.com/a/b/releases/tag/v1",
                "motivation": "M",
                "acceptance": ["A1", "A2"],
                "change_points": ["C1"],
                "priority": "high",
            },
            "REQ-20260101-0000-1",
            created_at="2026-01-01T00:00:00Z",
        )
        self.assertTrue(md.startswith("# REQ-20260101-0000-1: T"))
        for needle in ("- source: github", "- priority: high", "- [ ] A1", "- C1"):
            self.assertIn(needle, md)


if __name__ == "__main__":
    unittest.main()
