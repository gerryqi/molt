"""Test scout rejected-draft logging and audit integration."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from molt.config import Settings
from molt import planner, scout
from molt.ledger import Ledger


def _make_settings(tmp):
    s = Settings.__new__(Settings)
    s.ledger_path = str(Path(tmp) / "ledger.db")
    s.repo_root = tmp
    s.requirements_dir = Path(tmp) / "requirements"
    s.state_dir = Path(tmp) / "state"
    s.arxiv_queries = ()
    s.github_watchlist = ()
    s.github_token = ""
    s.interval_seconds = 3600
    s.llm_budget_max = 999999
    return s


def _make_fake_client(requirements):
    c = MagicMock()
    c.complete_json = MagicMock(return_value={"requirements": requirements})
    c.snapshot = MagicMock(return_value={})
    return c


def _collect_one(settings, log):
    return [{
        "external_id": "arxiv:test-rej-1",
        "source": "arxiv",
        "title": "self-improving agent",
        "url": "https://arxiv.org/abs/test-rej-1",
        "summary": "about self improvement via eval",
        "published": "2025-01-01",
    }]


def _collect_empty(settings, log):
    return []


class TestScoutRejectedAudit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def _run_with_capture(self, settings, ledger, client, collect):
        captured = []
        orig = ledger.audit
        def spy(*args, **kw):
            captured.append(args)
            return orig(*args, **kw)
        ledger.audit = spy
        logs = []
        summary = scout.run_cycle(
            settings, ledger=ledger, client=client,
            collect=collect, log=lambda m: logs.append(m),
            now=1700000000.0,
        )
        ledger.audit = orig
        return captured, logs, summary

    def _get_cycle_details(self, captured):
        for args in captured:
            if len(args) >= 2 and args[1] == "cycle_done":
                return args[3] if len(args) >= 4 else {}
        return {}

    def test_rejected_list_in_audit_and_logs(self):
        """Draft rejected by rules appears in audit rejected field and logs."""
        settings = _make_settings(self.tmp)
        ledger = Ledger(settings.ledger_path)
        try:
            planner.LAST_REJECTED = []
            # Draft referencing evaluation/ path should be rejected
            draft = {
                "title": "Add evaluation harness",
                "source": "arxiv",
                "source_url": "https://arxiv.org/abs/test-rej-1",
                "motivation": "improve testing",
                "acceptance": ["evaluation/harness.py works"],
                "change_points": ["evaluation/harness.py"],
                "priority": "medium",
            }
            client = _make_fake_client([draft])
            captured, logs, summary = self._run_with_capture(
                settings, ledger, client, _collect_one
            )
            details = self._get_cycle_details(captured)
            # rejected field exists and has entries
            self.assertIn("rejected", details)
            self.assertGreaterEqual(len(details["rejected"]), 1)
            rej = details["rejected"][0]
            self.assertEqual(rej["title"], "Add evaluation harness")
            self.assertTrue(any("non_writable_path" in r for r in rej["reasons"]))
            # dropped_by_rules matches rejected count
            self.assertEqual(details["dropped_by_rules"], len(details["rejected"]))
            # log line present
            rej_logs = [m for m in logs if "[scout] rejected draft:" in m]
            self.assertGreaterEqual(len(rej_logs), 1)
            self.assertIn("Add evaluation harness", rej_logs[0])
        finally:
            ledger.close()

    def test_no_residual_when_no_fresh(self):
        """When fresh=0, dropped_by_rules must be 0 even with prior LAST_REJECTED."""
        settings = _make_settings(self.tmp)
        ledger = Ledger(settings.ledger_path)
        try:
            # Simulate residual from previous round
            planner.LAST_REJECTED = [
                {"title": "ghost", "reasons": ["old_reason"]}
            ]
            client = _make_fake_client([])
            captured, logs, summary = self._run_with_capture(
                settings, ledger, client, _collect_empty
            )
            details = self._get_cycle_details(captured)
            self.assertEqual(details["dropped_by_rules"], 0)
            self.assertEqual(details["rejected"], [])
        finally:
            ledger.close()

    def test_no_rejected_drafts_yields_empty_list(self):
        """When all drafts pass, rejected is empty and dropped_by_rules=0."""
        settings = _make_settings(self.tmp)
        ledger = Ledger(settings.ledger_path)
        try:
            planner.LAST_REJECTED = []
            draft = {
                "title": "Improve scout logging",
                "source": "arxiv",
                "source_url": "https://arxiv.org/abs/test-rej-1",
                "motivation": "better observability",
                "acceptance": ["scout.py logs cycle timing"],
                "change_points": ["scout.py"],
                "priority": "medium",
            }
            client = _make_fake_client([draft])
            captured, logs, summary = self._run_with_capture(
                settings, ledger, client, _collect_one
            )
            details = self._get_cycle_details(captured)
            self.assertEqual(details["rejected"], [])
            self.assertEqual(details["dropped_by_rules"], 0)
        finally:
            ledger.close()


if __name__ == "__main__":
    unittest.main()
