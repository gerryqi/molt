"""Tests for REQ-20261224-0234-3: recovery ledger and prompt injection."""

import unittest

from molt import scout, world


class RecoveryLedgerTests(unittest.TestCase):
    def test_write_then_read_back(self):
        ledger = world.RecoveryLedger()
        record = ledger.write("tests/auto/test_x.py failed", "fix x.py", task_id="t1")
        self.assertEqual(record["kind"], "recovery_case")
        entries = ledger.entries()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["failed_signature"], "tests/auto/test_x.py failed")
        self.assertEqual(entries[0]["edit_summary"], "fix x.py")

    def test_prompt_contains_hit_and_excludes_miss(self):
        ledger = world.RecoveryLedger()
        ledger.write("test_alpha failed", "change alpha.py")
        ledger.write("test_beta failed", "change beta.py")
        hit = ledger.build_prompt("test_alpha")
        self.assertIn("test_alpha", hit)
        self.assertIn("change alpha.py", hit)
        self.assertNotIn("test_beta", hit)
        self.assertEqual(ledger.build_prompt("not_present_signature"), "")

    def test_prompt_limit_keeps_most_recent(self):
        ledger = world.RecoveryLedger()
        for i in range(5):
            ledger.write(f"same_sig error {i}", f"fix {i}")
        prompt = ledger.build_prompt("same_sig", limit=2)
        self.assertIn("fix 4", prompt)
        self.assertIn("fix 3", prompt)
        self.assertNotIn("fix 0", prompt)

    def test_record_on_success_requires_retry(self):
        ledger = world.RecoveryLedger()
        self.assertIsNone(
            scout.record_recovery_on_success(
                ledger,
                failed_signature="test_fail",
                edit_summary="fix",
                retried=False,
            )
        )
        self.assertEqual(ledger.entries(), [])
        rec = scout.record_recovery_on_success(
            ledger,
            failed_signature="test_fail",
            edit_summary="fix",
            retried=True,
            task_id="t9",
        )
        self.assertEqual(rec["kind"], "recovery_case")
        self.assertEqual(len(ledger.entries()), 1)

    def test_retry_submit_writes_only_on_retry_success(self):
        ledger = world.RecoveryLedger()
        calls = {"n": 0}

        def attempt():
            calls["n"] += 1
            if calls["n"] == 1:
                return False, "tests/auto/test_retry.py failed", ""
            return True, "ok", "edit src/molt/x.py"

        ok, _feedback, _summary = scout.retry_submit_with_recovery(ledger, attempt, task_id="t2")
        self.assertTrue(ok)
        entries = ledger.entries()
        self.assertEqual(len(entries), 1)
        self.assertIn("test_retry.py", entries[0]["failed_signature"])
        self.assertIn("x.py", entries[0]["edit_summary"])

    def test_first_try_success_writes_nothing(self):
        ledger = world.RecoveryLedger()

        def attempt():
            return True, "ok", "edit src/molt/y.py"

        ok, _feedback, _summary = scout.retry_submit_with_recovery(ledger, attempt)
        self.assertTrue(ok)
        self.assertEqual(ledger.entries(), [])


if __name__ == "__main__":
    unittest.main()
