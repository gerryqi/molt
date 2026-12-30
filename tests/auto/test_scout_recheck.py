"""Tests for bounded recheck replacing one-shot mark_seen."""

import json
import unittest

from molt.scout import RECHECK_COUNTS_KEY, RECHECK_MAX, apply_mark_seen_policy


class FakeLedger:
    def __init__(self):
        self._meta: dict[str, str] = {}
        self._seen: set[str] = set()

    def mark_seen(self, ids: list[str]) -> None:
        self._seen.update(ids)

    def is_seen(self, eid: str) -> bool:
        return eid in self._seen

    def get_meta(self, key: str, default: str = "") -> str:
        return self._meta.get(key, default)

    def set_meta(self, key: str, value: str) -> None:
        self._meta[key] = value


class TestScoutRecheck(unittest.TestCase):
    def setUp(self):
        self.ledger = FakeLedger()
        self.fresh = [
            {"external_id": "github:foo#v1", "source": "github", "title": "T1", "url": "u1", "summary": "s1"},
            {"external_id": "arxiv:2401.0001", "source": "arxiv", "title": "T2", "url": "u2", "summary": "s2"},
        ]

    def test_rejected_round_does_not_blacklist(self):
        apply_mark_seen_policy(self.ledger, self.fresh, drafts_count=0, rejected_count=3)
        for item in self.fresh:
            self.assertFalse(self.ledger.is_seen(item["external_id"]))
        counts = json.loads(self.ledger.get_meta(RECHECK_COUNTS_KEY, "{}"))
        for item in self.fresh:
            self.assertEqual(counts[item["external_id"]], 1)

    def test_force_blacklist_after_two_rechecks(self):
        apply_mark_seen_policy(self.ledger, self.fresh, drafts_count=0, rejected_count=1)
        for item in self.fresh:
            self.assertFalse(self.ledger.is_seen(item["external_id"]))
        apply_mark_seen_policy(self.ledger, self.fresh, drafts_count=0, rejected_count=1)
        for item in self.fresh:
            self.assertTrue(self.ledger.is_seen(item["external_id"]))
        counts = json.loads(self.ledger.get_meta(RECHECK_COUNTS_KEY, "{}"))
        for item in self.fresh:
            self.assertEqual(counts[item["external_id"]], RECHECK_MAX)

    def test_llm_empty_no_rejection_marks_seen(self):
        apply_mark_seen_policy(self.ledger, self.fresh, drafts_count=0, rejected_count=0)
        for item in self.fresh:
            self.assertTrue(self.ledger.is_seen(item["external_id"]))

    def test_produces_cards_marks_seen(self):
        apply_mark_seen_policy(self.ledger, self.fresh, drafts_count=1, rejected_count=5)
        for item in self.fresh:
            self.assertTrue(self.ledger.is_seen(item["external_id"]))


if __name__ == "__main__":
    unittest.main()
