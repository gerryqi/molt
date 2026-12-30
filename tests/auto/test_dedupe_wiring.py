import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from molt import scout
from molt.ledger import Ledger


class StubClient:
    def __init__(self, drafts):
        self.drafts = drafts

    def complete_json(self, *args, **kwargs):
        return {"requirements": self.drafts}

    def snapshot(self):
        return {}


def _draft(title):
    return {
        "title": title,
        "node_id": "",
        "source": "github",
        "source_url": "http://example.test/item-1",
        "motivation": "why",
        "acceptance": ["a1", "a2"],
        "change_points": [],
        "priority": "medium",
    }


class DedupeWiringTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.requirements_dir = root / "requirements"
        self.state_dir = root / "state"
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.settings = SimpleNamespace(
            ledger_path=root / "ledger.db",
            state_dir=self.state_dir,
            repo_root=root,
            requirements_dir=self.requirements_dir,
        )
        self.ledger = Ledger(self.settings.ledger_path)
        self.audit_calls = []
        real_audit = self.ledger.audit

        def capture(actor, action, target, details=None):
            self.audit_calls.append((action, details or {}))
            return real_audit(actor, action, target, details)

        self.ledger.audit = capture

    def tearDown(self):
        try:
            self.ledger.close()
        finally:
            self.tmp.cleanup()

    def _cycle_done_details(self):
        for action, details in self.audit_calls:
            if action == "cycle_done":
                return details
        return {}

    def _add_existing(self, req_id, title, status):
        self.ledger.add_requirement(
            {
                "req_id": req_id,
                "title": title,
                "source": "github",
                "source_url": "",
                "priority": "medium",
                "status": status,
                "md_path": "",
                "motivation": "",
                "acceptance": [],
                "change_points": [],
                "node_id": "",
            }
        )

    def _run_cycle(self, drafts):
        items = [
            {
                "external_id": "ext-1",
                "source": "github",
                "title": "world item",
                "url": "http://example.test/item-1",
                "summary": "s",
                "published": "",
            }
        ]
        client = StubClient(drafts)
        with patch("molt.scout.seed.load_seed", return_value={"mode": "test"}), patch(
            "molt.scout.seed.ensure_seed_version", return_value=1
        ), patch("molt.scout.features.sync", return_value=[]), patch(
            "molt.scout.features.tree_text", return_value=""
        ), patch("molt.scout.sandbox.set_activity", lambda *a, **k: None):
            return scout.run_cycle(
                self.settings,
                ledger=self.ledger,
                client=client,
                collect=lambda _s, _l: items,
                log=lambda _m: None,
            )

    def test_batch_duplicate_writes_once(self):
        summary = self._run_cycle([_draft("Add self retry"), _draft("Add self retry")])
        self.assertEqual(len(summary["written"]), 1)
        files = list(self.requirements_dir.glob("*.md"))
        self.assertEqual(len(files), 1)
        rows = self.ledger.rows("SELECT * FROM requirements")
        self.assertEqual(len(rows), 1)
        self.assertEqual(self._cycle_done_details().get("dropped_duplicates", 0), 0)

    def test_existing_ledger_title_drops_draft(self):
        self._add_existing("REQ-OLD-1", "Add self retry", "proposed")
        summary = self._run_cycle([_draft("Add self retry!")])
        self.assertEqual(summary["written"], [])
        self.assertEqual(summary.get("dropped_duplicates"), 1)
        if self.requirements_dir.exists():
            self.assertEqual(list(self.requirements_dir.glob("*.md")), [])
        rows = self.ledger.rows("SELECT * FROM requirements")
        self.assertEqual(len(rows), 1)
        self.assertEqual(self._cycle_done_details().get("dropped_duplicates"), 1)

    def test_deployed_ledger_title_does_not_drop_draft(self):
        self._add_existing("REQ-OLD-2", "Add self retry", "deployed")
        summary = self._run_cycle([_draft("Add self retry!")])
        self.assertEqual(len(summary["written"]), 1)
        self.assertEqual(summary.get("dropped_duplicates", 0), 0)
        rows = self.ledger.rows("SELECT * FROM requirements")
        self.assertEqual(len(rows), 2)
        self.assertEqual(self._cycle_done_details().get("dropped_duplicates"), 0)

    def test_proposed_near_title_still_drops_draft(self):
        self._add_existing("REQ-OLD-3", "Add self retry", "proposed")
        summary = self._run_cycle([_draft("Add self retry now")])
        self.assertEqual(summary["written"], [])
        self.assertEqual(summary.get("dropped_duplicates"), 1)
        rows = self.ledger.rows("SELECT * FROM requirements")
        self.assertEqual(len(rows), 1)


if __name__ == "__main__":
    unittest.main()
