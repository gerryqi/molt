import unittest
from unittest.mock import MagicMock

from molt.scout import filter_stale_knowledge, STALE_KNOWLEDGE_CYCLE_THRESHOLD


class TestStaleKnowledge(unittest.TestCase):
    def _make_ledger(self):
        events = []
        ledger = MagicMock()
        ledger.audit = lambda *a, **kw: events.append({"args": a, "kwargs": kw})
        return ledger, events

    def test_stale_entry_skipped_and_event_written(self):
        ledger, events = self._make_ledger()
        entries = [
            {"id": "k1", "last_validated_cycle": 0, "title": "old knowledge"},
            {"id": "k2", "last_validated_cycle": 4, "title": "fresh knowledge"},
            {"id": "k3", "last_validated_cycle": 2, "title": "edge knowledge"},
        ]
        current_cycle = 5
        result = filter_stale_knowledge(ledger, entries, current_cycle)
        kept_ids = [e["id"] for e in result]
        self.assertNotIn("k1", kept_ids)
        self.assertIn("k2", kept_ids)
        self.assertIn("k3", kept_ids)
        stale_events = [ev for ev in events if ev["args"][1] == "stale_skipped"]
        self.assertEqual(len(stale_events), 1)
        self.assertEqual(stale_events[0]["args"][0], "scout")
        payload = stale_events[0]["args"][3]
        self.assertEqual(payload["entry_id"], "k1")
        self.assertEqual(payload["cycle_diff"], 5)

    def test_no_last_validated_cycle_kept(self):
        ledger, events = self._make_ledger()
        entries = [{"id": "k4", "title": "no cycle info"}]
        result = filter_stale_knowledge(ledger, entries, 10)
        self.assertEqual(len(result), 1)
        self.assertEqual(len(events), 0)

    def test_threshold_boundary_not_skipped(self):
        ledger, events = self._make_ledger()
        entries = [{"id": "k5", "last_validated_cycle": 2, "title": "boundary"}]
        result = filter_stale_knowledge(ledger, entries, 5)
        self.assertEqual(len(result), 1)
        self.assertEqual(len(events), 0)

    def test_threshold_is_3(self):
        self.assertEqual(STALE_KNOWLEDGE_CYCLE_THRESHOLD, 3)


if __name__ == "__main__":
    unittest.main()
