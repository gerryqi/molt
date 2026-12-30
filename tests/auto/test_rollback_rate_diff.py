import unittest

from molt import planner


class TestRollbackRateDiff(unittest.TestCase):
    def setUp(self):
        planner.ROLLBACK_LOG.clear()

    def test_log_records_both_rates_and_diff(self):
        rec = planner.record_rollback_decision(0.9, 0.7, threshold=0.1)
        self.assertEqual(rec["visible_pass_rate"], 0.9)
        self.assertEqual(rec["audit_pass_rate"], 0.7)
        self.assertAlmostEqual(rec["rate_diff"], 0.2)
        logged = planner.ROLLBACK_LOG[-1]
        self.assertEqual(logged["visible_pass_rate"], 0.9)
        self.assertEqual(logged["audit_pass_rate"], 0.7)
        self.assertAlmostEqual(abs(logged["visible_pass_rate"] - logged["audit_pass_rate"]), 0.2)

    def test_rollback_triggered_when_diff_over_threshold(self):
        rec = planner.record_rollback_decision(1.0, 0.5, threshold=0.1)
        self.assertTrue(rec["rollback"])
        self.assertTrue(planner.ROLLBACK_LOG[-1]["rollback"])

    def test_no_rollback_within_threshold(self):
        rec = planner.record_rollback_decision(1.0, 0.95, threshold=0.1)
        self.assertFalse(rec["rollback"])

    def test_default_threshold_used(self):
        rec = planner.record_rollback_decision(0.9, 0.7)
        self.assertEqual(rec["threshold"], planner.ROLLBACK_RATE_DIFF_THRESHOLD)
        self.assertTrue(rec["rollback"])


if __name__ == "__main__":
    unittest.main()
