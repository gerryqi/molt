"""B-10 secret hygiene checks: redaction, ledger scan, state scan, repo scan."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from molt import secret_hygiene
from molt.ledger import Ledger

FAKE_KEYS = {
    "github_pat": "github_pat_11ABCDEFG0123456789_abcdefghijklmnopqrstuvwxyz",
    "ghp": "ghp_abcdefghijklmnopqrstuvwxyz123456",
    "sk": "sk-abcdefghijklmnopqrstuvwxyz123456",
    "api_key": "api_key=supersecretvalue123",
}


class SecretHygieneTest(unittest.TestCase):
    def test_redact_and_detect_patterns(self):
        for name, secret in FAKE_KEYS.items():
            self.assertTrue(secret_hygiene.has_secret(secret), name)
            redacted = secret_hygiene.redact_text(f"value: {secret} tail")
            self.assertNotIn(secret, redacted)
            self.assertIn("[REDACTED]", redacted)
            self.assertFalse(secret_hygiene.has_secret(redacted))
        clean = "this text mentions token: [REDACTED] and api_key=*** safely"
        self.assertFalse(secret_hygiene.has_secret(clean))

    def test_ledger_audit_redacts_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            led = Ledger(str(Path(tmp) / "ledger.sqlite"))
            try:
                led.audit("steward", "test_action", "task:1", {"note": FAKE_KEYS["sk"], "nested": {"k": FAKE_KEYS["ghp"]}})
                row = led.rows("SELECT details_json FROM events WHERE action = 'test_action'")[0]
                self.assertNotIn(FAKE_KEYS["sk"], row["details_json"])
                self.assertNotIn(FAKE_KEYS["ghp"], row["details_json"])
                self.assertIn("[REDACTED]", row["details_json"])
                json.loads(row["details_json"])
                self.assertTrue(led.verify_audit())
                self.assertEqual(secret_hygiene.scan_ledger(led), [])
            finally:
                led.close()

    def test_ledger_scan_detects_leaked_secret_in_free_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            led = Ledger(str(Path(tmp) / "ledger.sqlite"))
            try:
                kid = led.add_knowledge("clean lesson", kind="lesson", source="system")
                led.conn.execute("UPDATE knowledge SET content = ? WHERE id = ?", (f"leaked {FAKE_KEYS['sk']}", kid))
                led.conn.commit()
                violations = secret_hygiene.scan_ledger(led)
                self.assertTrue(any("knowledge#" in item for item in violations), violations)
            finally:
                led.close()

    def test_state_scan_blocks_env_and_non_sqlite_backups(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state"
            (state / "backups").mkdir(parents=True)
            (state / "backups" / "ok.sqlite").write_bytes(b"sqlite")
            self.assertEqual(secret_hygiene.scan_state(state), [])
            (state / ".env").write_text("MOLT_LLM_API_KEY=x\n", encoding="utf-8")
            (state / "versions" / "v1" / "src").mkdir(parents=True)
            (state / "versions" / "v1" / "src" / ".env").write_text("secret", encoding="utf-8")
            (state / "backups" / "archive.tar").write_bytes(b"tar")
            violations = secret_hygiene.scan_state(state)
            self.assertTrue(any(".env" in item for item in violations))
            self.assertTrue(any("non-sqlite backup" in item for item in violations))

    def test_state_scan_tolerates_tracked_env_templates_content_still_scanned(self):
        """`.env.example/.sample/.template` ship in every git checkout under state/
        (artisan worktrees); name is tolerated but content is still scanned, and an
        empty `MOLT_LLM_API_KEY=*** line must not false-positive on the next
        comment line (regex cross-line \\S+ defect guard)."""
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state"
            wt = state / "worktrees" / "task-1"
            wt.mkdir(parents=True)
            (wt / ".env.example").write_text("MOLT_LLM_API_KEY=\n# fill me in\n", encoding="utf-8")
            self.assertEqual(secret_hygiene.scan_state(state), [])
            (wt / ".env.sample").write_text("MOLT_LLM_API_KEY=sk-abcdefghij012345678\n", encoding="utf-8")
            violations = secret_hygiene.scan_state(state)
            self.assertTrue(any("env template" in item for item in violations), violations)
            (wt / ".env.production").write_text("MOLT_LLM_API_KEY=\n", encoding="utf-8")
            self.assertTrue(
                any("forbidden env file" in item for item in secret_hygiene.scan_state(state))
            )

    def test_repo_scan_requires_env_ignore_and_clean_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "src").mkdir()
            (repo / ".gitignore").write_text("state/\n", encoding="utf-8")
            (repo / "src" / "app.py").write_text("print('hello')\n", encoding="utf-8")
            bad = secret_hygiene.scan_repo(repo)
            self.assertFalse(bad["ok"])
            self.assertTrue(any(".gitignore does not ignore .env" in item for item in bad["violations"]))
            (repo / ".gitignore").write_text("state/\n.env\n", encoding="utf-8")
            clean = secret_hygiene.scan_repo(repo)
            self.assertTrue(clean["ok"], clean["violations"])
            (repo / "scripts").mkdir()
            (repo / "scripts" / "deploy.sh").write_text(f"export TOKEN={FAKE_KEYS['github_pat']}\n", encoding="utf-8")
            dirty = secret_hygiene.scan_repo(repo)
            self.assertFalse(dirty["ok"])
            self.assertTrue(any("scripts" in item and "deploy.sh" in item for item in dirty["violations"]))

    def test_scan_all_clean_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "src").mkdir()
            (repo / ".gitignore").write_text("state/\n.env\n", encoding="utf-8")
            (repo / "src" / "clean.py").write_text("VALUE = 1\n", encoding="utf-8")
            state = repo / "state"
            (state / "backups").mkdir(parents=True)
            led = Ledger(str(state / "ledger.sqlite"))
            try:
                led.add_knowledge("clean knowledge", kind="lesson", source="system")
            finally:
                led.close()
            result = secret_hygiene.scan_all(repo, state / "ledger.sqlite", state)
            self.assertTrue(result["ok"], result["violations"])


if __name__ == "__main__":
    unittest.main()
