"""Knowledge trust tiers, write whitelist and legacy-row migration tests (B-03)."""

from __future__ import annotations

import hashlib
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from molt import artisan, ledger as ledger_module
from molt.ledger import Ledger


class KnowledgeTrustWriteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.led = Ledger(str(Path(self.tmp.name) / "ledger.sqlite"))
        self.addCleanup(self.led.close)

    def test_write_whitelist_source_and_trust(self):
        kid = self.led.add_knowledge("deploy note from anchor", kind="deployment", source="anchor")
        row = self.led.rows("SELECT * FROM knowledge WHERE id = ?", (kid,))[0]
        self.assertEqual(row["trust"], "internal_verified")
        self.assertEqual(row["source"], "anchor")
        self.assertEqual(row["sha256"], hashlib.sha256("deploy note from anchor".encode()).hexdigest())
        self.assertEqual(row["expires_at"], "")
        operator_id = self.led.add_knowledge("operator hint", source="operator")
        self.assertEqual(self.led.rows("SELECT trust FROM knowledge WHERE id = ?", (operator_id,))[0]["trust"], "operator")
        with self.assertRaises(ValueError):
            self.led.add_knowledge("bad source", source="world-crawler")
        with self.assertRaises(ValueError):
            self.led.add_knowledge("bad trust", trust="super-trusted")
        with self.assertRaises(ValueError):
            self.led.add_knowledge("cannot write legacy", trust="legacy")
        with self.assertRaises(ValueError):
            self.led.add_knowledge("   ", kind="lesson")

    def test_cleaning_rejects_urls_secrets_and_long_text(self):
        bad_contents = [
            "see https://example.com/paper for details",
            "duplicate at www.example.org/doc",
            "api_key=abcd1234",
            "token: super-secret-value",
            "Authorization Bearer abcdef123456",
            "sk-abcdefgh12345678",
            "read .env before editing",
            "x" * (ledger_module.MAX_KNOWLEDGE_CHARS + 1),
        ]
        for content in bad_contents:
            with self.subTest(content=content[:30]):
                with self.assertRaises(ValueError):
                    self.led.add_knowledge(content, kind="lesson", source="steward")
        self.assertEqual(self.led.rows("SELECT COUNT(*) AS n FROM knowledge")[0]["n"], 0)
        # valid text with a clean mention of "secret" is still accepted
        kid = self.led.add_knowledge("keep the secret threshold strict in hidden tests", source="steward")
        self.assertGreater(kid, 0)

    def test_expires_at_normalization_and_validation(self):
        kid = self.led.add_knowledge("short lived lesson", source="steward", expires_at="2099-01-01T08:00:00Z")
        row = self.led.rows("SELECT expires_at FROM knowledge WHERE id = ?", (kid,))[0]
        self.assertEqual(row["expires_at"], "2099-01-01T08:00:00+00:00")
        with self.assertRaises(ValueError):
            self.led.add_knowledge("bad expiry", source="steward", expires_at="not-a-date")


class KnowledgePromptFilterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.led = Ledger(str(Path(self.tmp.name) / "ledger.sqlite"))
        self.addCleanup(self.led.close)

    def test_only_trusted_unexpired_entries_reach_prompts(self):
        self.led.add_knowledge("operator verified hint", source="operator")
        self.led.add_knowledge("steward verified lesson", source="steward")
        self.led.add_knowledge("telemetry only row", source="steward", trust="internal_telemetry")
        self.led.add_knowledge("external row", source="scout", trust="external_untrusted")
        self.led.add_knowledge("quarantined row", source="scout", trust="quarantine")
        expired_at = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")
        self.led.add_knowledge("expired verified lesson", source="steward", expires_at=expired_at)
        future_at = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(timespec="seconds")
        self.led.add_knowledge("future verified lesson", source="steward", expires_at=future_at)

        prompt_rows = self.led.recent_prompt_knowledge(20)
        contents = {row["content"] for row in prompt_rows}
        self.assertEqual(
            contents,
            {"operator verified hint", "steward verified lesson", "future verified lesson"},
        )
        for blocked in ("telemetry only row", "external row", "quarantined row", "expired verified lesson"):
            self.assertNotIn(blocked, contents)
        # self snapshot (used in planner prompts) must use the same prompt-safe view
        snapshot = self.led.self_snapshot()
        self.assertEqual(set(snapshot["recent_knowledge"]), contents)
        # artisan knowledge injection uses the prompt-safe view too
        prepared = artisan.prepare_knowledge(self.led, "")
        self.assertEqual({entry["text"] for entry in prepared}, contents)

    def test_low_trust_rows_stay_visible_to_control_plane(self):
        self.led.add_knowledge("external motivation", source="scout", trust="external_untrusted")
        rows = self.led.rows("SELECT trust, source FROM knowledge")
        self.assertEqual(rows[0]["trust"], "external_untrusted")
        self.assertEqual(self.led.recent_knowledge(10)[0]["content"], "external motivation")


class LegacyKnowledgeMigrationTest(unittest.TestCase):
    OLD_KNOWLEDGE = """
    CREATE TABLE knowledge (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kind TEXT NOT NULL DEFAULT 'lesson',
        content TEXT NOT NULL,
        refs TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    );
    INSERT INTO knowledge(kind, content, refs, created_at) VALUES
        ('lesson', 'legacy lesson alpha', 'REQ-OLD-1', '2026-01-01'),
        ('deployment', 'legacy deployment beta', '', '2026-01-02');
    """

    def test_old_rows_become_legacy_and_leave_prompts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.sqlite"
            conn = sqlite3.connect(str(path))
            conn.executescript(self.OLD_KNOWLEDGE)
            conn.execute("PRAGMA user_version = 2")
            conn.commit()
            conn.close()

            led = Ledger(str(path))
            try:
                version = led.conn.execute("PRAGMA user_version").fetchone()[0]
                self.assertEqual(version, ledger_module.SCHEMA_VERSION)
                rows = led.rows("SELECT id, content, trust, source, sha256, expires_at FROM knowledge ORDER BY id")
                self.assertEqual(len(rows), 2)
                for row in rows:
                    self.assertEqual(row["trust"], "legacy")
                    self.assertEqual(row["source"], "legacy_migration")
                    self.assertEqual(row["sha256"], hashlib.sha256(row["content"].encode()).hexdigest())
                    self.assertEqual(row["expires_at"], "")
                # legacy rows are hidden from prompt paths
                self.assertEqual(led.recent_prompt_knowledge(10), [])
                self.assertEqual(led.self_snapshot()["recent_knowledge"], [])
                self.assertEqual(artisan.prepare_knowledge(led, ""), [])
                # new verified writes still flow into prompts deterministically
                led.add_knowledge("post-migration verified lesson", source="operator")
                first = [row["content"] for row in led.recent_prompt_knowledge(10)]
                second = [row["content"] for row in led.recent_prompt_knowledge(10)]
                self.assertEqual(first, ["post-migration verified lesson"])
                self.assertEqual(first, second)
            finally:
                led.close()
            # reopening stays idempotent
            again = Ledger(str(path))
            try:
                self.assertEqual(again.conn.execute("PRAGMA user_version").fetchone()[0], ledger_module.SCHEMA_VERSION)
                self.assertEqual(again.rows("SELECT COUNT(*) AS n FROM knowledge")[0]["n"], 3)
                old = again.rows("SELECT trust FROM knowledge WHERE content = 'legacy lesson alpha'")[0]
                self.assertEqual(old["trust"], "legacy")
            finally:
                again.close()


if __name__ == "__main__":
    unittest.main()
