"""Tests for the recovery_case memory admission gate."""

from __future__ import annotations

import unittest

try:
    from src.molt import memory_gate
except ImportError:  # pragma: no cover
    from molt import memory_gate


class TestMemoryGate(unittest.TestCase):
    def test_missing_reuse_evidence_is_quarantined(self):
        records = [
            {"kind": "recovery_case", "failed_signature": "a", "reuse_success_count": 0},
            {"kind": "recovery_case", "failed_signature": "b", "reuse_success_count": 1},
        ]
        result = memory_gate.filter_injectable(records)
        injectable = result["injectable"]
        self.assertEqual([r.get("failed_signature") for r in injectable], ["b"])
        quarantined = result["quarantined"]
        self.assertEqual(len(quarantined), 1)
        self.assertEqual(quarantined[0]["status"], "quarantined")
        self.assertEqual(quarantined[0]["record"]["failed_signature"], "a")

    def test_deploy_quota_triggers_expired(self):
        records = [
            {
                "kind": "recovery_case",
                "failed_signature": "c",
                "reuse_success_count": 0,
                "deploy_count": 3,
            }
        ]
        result = memory_gate.filter_injectable(records, max_deploy_count=3)
        self.assertEqual(result["injectable"], [])
        self.assertEqual(len(result["expired"]), 1)
        entry = result["expired"][0]
        self.assertEqual(entry["status"], "expired")
        self.assertEqual(entry["cause"], "expired")
        again = memory_gate.filter_injectable(records, max_deploy_count=3)
        self.assertEqual(again["injectable"], [])
        self.assertTrue(any(e.get("cause") == "expired" for e in again["statuses"]))


if __name__ == "__main__":
    unittest.main()
