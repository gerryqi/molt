"""llm_trace ledger DAO + LLMClient trace emission (schema v8, 2026-12-29)."""

import tempfile
import unittest

from molt import secret_hygiene
from molt.ledger import Ledger


class LedgerTraceTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = f"{self._tmp.name}/ledger.sqlite"
        self.led = Ledger(self.path)
        self.addCleanup(self.led.close)

    def test_schema_migrated_to_v8(self):
        # Name kept for W-07 regression-baseline stability; assertion tracks SCHEMA_VERSION.
        from molt.ledger import SCHEMA_VERSION

        row = self.led.conn.execute("PRAGMA user_version").fetchone()
        self.assertEqual(int(row[0]), SCHEMA_VERSION)
        tables = {
            r[0]
            for r in self.led.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        self.assertIn("llm_trace", tables)

    def test_add_truncates_and_redacts(self):
        self.led.add_llm_trace(
            {
                "role": "artisan",
                "task_id": 91,
                "purpose": "p" * 80,
                "preview_out": "x" * 900,
                "error": "failed with api_key=abcdefghij12345",
                "elapsed_s": 3.14159,
            }
        )
        row = self.led.recent_llm_traces(role="artisan")[0]
        self.assertLessEqual(len(row["purpose"]), 48)
        self.assertEqual(len(row["preview_out"]), 400)
        self.assertEqual(row["error"], secret_hygiene.redact_text("failed with api_key=abcdefghij12345"))
        self.assertNotIn("abcdefghij", row["error"])
        self.assertAlmostEqual(row["elapsed_s"], 3.14, places=2)

    def test_retention_prunes_oldest(self):
        original = Ledger.LLM_TRACE_RETENTION
        Ledger.LLM_TRACE_RETENTION = 20
        try:
            for i in range(26):
                self.led.add_llm_trace({"role": "scout", "purpose": f"p{i}", "preview_out": str(i)})
            rows = self.led.recent_llm_traces(role="scout", limit=200)
            self.assertLessEqual(len(rows), 21)
            purposes = {r["purpose"] for r in rows}
            self.assertNotIn("p0", purposes)
            self.assertIn("p25", purposes)
        finally:
            Ledger.LLM_TRACE_RETENTION = original

    def test_filters_and_limit_cap(self):
        self.led.add_llm_trace({"role": "scout", "purpose": "planner"})
        self.led.add_llm_trace({"role": "artisan", "task_id": 5, "purpose": "candidate_diff"})
        self.assertEqual(len(self.led.recent_llm_traces(role="scout")), 1)
        self.assertEqual(len(self.led.recent_llm_traces(task_id=5)), 1)
        self.assertEqual(self.led.recent_llm_traces(role="scout", task_id=5), [])
        self.assertEqual(len(self.led.recent_llm_traces(limit=1)), 1)


class ClientTraceTest(unittest.TestCase):
    def test_emit_trace_records_binding_and_tokens(self):
        from molt.llm import LLMClient

        records = []
        client = LLMClient.__new__(LLMClient)  # no network: exercise the emit path only
        client.role = "artisan"
        client.task_id = None
        client._trace = records.append
        client.total_tokens = 1200
        client.calls = 3

        class _S:
            llm_model = "m1"

        client.settings = _S()
        client.bind(task_id=91)
        started = 0.0
        client._emit_trace(
            purpose="candidate_diff",
            messages=[{"content": "hello" * 600}, {"content": "second"}],
            started=started,
            tokens_before=200,
            ok=False,
            error="llm 500",
        )
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual(rec["role"], "artisan")
        self.assertEqual(rec["task_id"], 91)
        self.assertEqual(rec["purpose"], "candidate_diff")
        self.assertEqual(rec["tokens"], 1000)
        self.assertFalse(rec["ok"])
        self.assertEqual(rec["in_chars"], 3007)
        self.assertGreaterEqual(rec["elapsed_s"], 0)

    def test_emit_trace_without_sink_is_noop(self):
        from molt.llm import LLMClient

        client = LLMClient.__new__(LLMClient)
        client._trace = None
        client.role = "scout"
        client.task_id = None
        client._emit_trace(purpose="planner", messages=[], started=0.0, tokens_before=0, ok=True)

    def test_ledger_trace_sink_writes_and_swallows(self):
        from molt.llm import ledger_trace_sink

        with tempfile.TemporaryDirectory() as tmp:
            path = f"{tmp}/l.sqlite"
            sink = ledger_trace_sink(path)
            sink({"role": "steward", "purpose": "review", "tokens": 7})
            led = Ledger(path)
            try:
                rows = led.recent_llm_traces(role="steward")
            finally:
                led.close()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["purpose"], "review")
            # best-effort: a broken path must never raise into the LLM call site
            broken = ledger_trace_sink(f"{tmp}/missing-dir/x.sqlite")
            broken({"role": "steward"})


if __name__ == "__main__":
    unittest.main()
