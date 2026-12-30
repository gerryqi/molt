"""Contract: scout.run_cycle works end to end with a fake LLM and local items (no network)."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from molt import scout
from molt.ledger import Ledger

from .fakes import FakeLLMClient, make_settings

ITEMS = [
    {
        "external_id": "http://arxiv.org/abs/2612.99999v1",
        "source": "arxiv",
        "title": "Self-evolving agents contract sample",
        "url": "http://arxiv.org/abs/2612.99999v1",
        "summary": "A survey of agents that improve their own prompts and code.",
        "published": "2026-12-20T00:00:00Z",
    }
]

DRAFT = {
    "title": "Contract reflection card for the self-evolution loop",
    "node_id": "",
    "source": "arxiv",
    "source_url": ITEMS[0]["url"],
    "priority": "high",
    "motivation": "Survey shows reflective self-improvement beats one-shot edits.",
    "acceptance": [
        "A failing test produces a written reflection card",
        "Second attempt improves score",
    ],
    "change_points": ["reflection card writer"],
}


class ScoutCycleContractTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="molt-contract-scout-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.settings = make_settings(self.tmp)
        self.led = Ledger(self.settings.ledger_path)
        self.addCleanup(self.led.close)

    def test_cycle_writes_requirement_without_network(self):
        client = FakeLLMClient([{"requirements": [DRAFT]}])
        summary = scout.run_cycle(
            self.settings,
            ledger=self.led,
            client=client,
            collect=lambda _settings, _log: list(ITEMS),
            log=lambda _message: None,
        )
        self.assertEqual(summary["errors"], [])
        self.assertEqual(summary["fetched"], 1)
        self.assertEqual(summary["fresh"], 1)
        self.assertEqual(len(summary["written"]), 1)
        self.assertEqual(len(client.calls), 1)
        # the requirement was persisted to the Ledger and to disk
        reqs = self.led.list_requirements(status="proposed", limit=5)
        self.assertEqual(len(reqs), 1)
        self.assertEqual(reqs[0]["title"], DRAFT["title"])
        md_path = Path(reqs[0]["md_path"])
        self.assertTrue(md_path.is_file())
        self.assertIn(DRAFT["title"], md_path.read_text(encoding="utf-8"))
        # seen marker + cycle audit are recorded
        self.assertTrue(self.led.is_seen(ITEMS[0]["external_id"]))
        cycle = self.led.rows(
            "SELECT details_json FROM events WHERE action = 'cycle_done' ORDER BY id DESC LIMIT 1"
        )[0]
        details = json.loads(cycle["details_json"])
        self.assertTrue(details["llm_called"])
        self.assertEqual(details["fresh"], 1)
        self.assertEqual(details["written"], 1)
        self.assertEqual(self.led.rows("SELECT COUNT(*) AS n FROM events WHERE action = 'requirement_created'")[0]["n"], 1)
        self.assertTrue(self.led.verify_audit())

    def test_empty_draft_list_marks_seen_and_writes_nothing(self):
        client = FakeLLMClient([{"requirements": []}])
        summary = scout.run_cycle(
            self.settings,
            ledger=self.led,
            client=client,
            collect=lambda _settings, _log: list(ITEMS),
            log=lambda _message: None,
        )
        self.assertEqual(summary["fresh"], 1)
        self.assertEqual(summary["written"], [])
        self.assertTrue(self.led.is_seen(ITEMS[0]["external_id"]))
        self.assertEqual(self.led.list_requirements(limit=10), [])

    def test_second_cycle_with_same_items_is_a_no_op(self):
        client = FakeLLMClient([{"requirements": [DRAFT]}])
        scout.run_cycle(
            self.settings,
            ledger=self.led,
            client=client,
            collect=lambda _settings, _log: list(ITEMS),
            log=lambda _message: None,
        )
        second = scout.run_cycle(
            self.settings,
            ledger=self.led,
            client=FakeLLMClient([]),
            collect=lambda _settings, _log: list(ITEMS),
            log=lambda _message: None,
        )
        self.assertEqual(second["fresh"], 0)
        self.assertEqual(second["written"], [])
        self.assertEqual(len(self.led.list_requirements(limit=10)), 1)


if __name__ == "__main__":
    unittest.main()
