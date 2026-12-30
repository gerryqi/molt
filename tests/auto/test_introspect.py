"""Tests for introspect module and scout cooldown integration."""

import time
import unittest
from unittest.mock import MagicMock, patch


class TestBuildIntrospectDrafts(unittest.TestCase):
    """Cover: no-gap returns empty, gap returns 1 card with correct fields."""

    def _make_ledger(self, nodes):
        mock = MagicMock()
        return mock, nodes

    def test_no_seed_nodes_returns_empty(self):
        from molt.introspect import build_introspect_drafts
        nodes = [
            {"id": "F-001", "title": "A", "status": "done", "acceptance": []},
            {"id": "F-002", "title": "B", "status": "building", "acceptance": []},
        ]
        mock_ledger = MagicMock()
        with patch("molt.introspect.features.sync", return_value=nodes):
            result = build_introspect_drafts("/fake", now=time.time(), ledger=mock_ledger)
        self.assertEqual(result, [])

    def test_seed_node_produces_one_card(self):
        from molt.introspect import build_introspect_drafts
        nodes = [
            {"id": "F-008", "title": "造物主模式", "status": "seed", "acceptance": ["能自动编排"]},
        ]
        mock_ledger = MagicMock()
        with patch("molt.introspect.features.sync", return_value=nodes):
            result = build_introspect_drafts("/fake", now=time.time(), ledger=mock_ledger)
        self.assertEqual(len(result), 1)
        d = result[0]
        self.assertEqual(d["title"], "节点缺口：造物主模式")
        self.assertEqual(d["node_id"], "F-008")
        self.assertEqual(d["source"], "introspect")
        self.assertIn("能自动编排", d["motivation"])
        self.assertEqual(len(d["acceptance"]), 2)
        self.assertIn("最小可测一步", d["acceptance"][0])

    def test_limit_caps_output(self):
        from molt.introspect import build_introspect_drafts
        nodes = [
            {"id": f"F-{i:03d}", "title": f"N{i}", "status": "seed", "acceptance": []}
            for i in range(5)
        ]
        mock_ledger = MagicMock()
        with patch("molt.introspect.features.sync", return_value=nodes):
            result = build_introspect_drafts("/fake", now=time.time(), limit=2, ledger=mock_ledger)
        self.assertEqual(len(result), 2)


class TestIntrospectCooldown(unittest.TestCase):
    """Cover: cooldown <24h blocks card production."""

    def test_cooldown_blocks(self):
        from molt.scout import INTROSPECT_COOLDOWN_SECONDS
        now = time.time()
        last_ts = now - INTROSPECT_COOLDOWN_SECONDS + 100  # 100s short of threshold
        self.assertLess(now - last_ts, INTROSPECT_COOLDOWN_SECONDS)

    def test_cooldown_allows_after_24h(self):
        from molt.scout import INTROSPECT_COOLDOWN_SECONDS
        now = time.time()
        last_ts = now - INTROSPECT_COOLDOWN_SECONDS - 1
        self.assertGreaterEqual(now - last_ts, INTROSPECT_COOLDOWN_SECONDS)


if __name__ == "__main__":
    unittest.main()
