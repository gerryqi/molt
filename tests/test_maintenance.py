"""Backup/restore and retention tests (stdlib only, temp state trees)."""

import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from molt import maintenance
from molt.config import Settings
from molt.ledger import SCHEMA_VERSION, Ledger, utcnow


def make_settings(tmp: str) -> Settings:
    root = Path(tmp)
    (root / "state").mkdir(parents=True, exist_ok=True)
    return Settings(
        repo_root=root,
        state_dir=root / "state",
        ledger_path=str(root / "state" / "ledger.sqlite"),
    )


class BackupTest(unittest.TestCase):
    def test_backup_creates_verified_snapshot_and_prunes(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            led = Ledger(settings.ledger_path)
            led.set_meta("active_version", "v1")
            led.audit("test", "seed_event", "test:1", {"n": 1})
            led.close()

            results = []
            for _ in range(3):
                info = maintenance.backup_ledger(settings, keep=2)
                self.assertEqual(info["integrity"], "ok")
                self.assertTrue(info["audit_ok"])
                self.assertEqual(info["schema_version"], SCHEMA_VERSION)
                self.assertTrue(Path(info["path"]).is_file())
                results.append(info)
            backups = maintenance.list_backups(settings)
            self.assertEqual(len(backups), 2)
            # pruned entry reported on the run that overflowed the keep window
            self.assertTrue(any(results[-1]["pruned"]))

    def test_restore_rejects_broken_hash_chain(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            led = Ledger(settings.ledger_path)
            led.set_meta("marker", "original")
            led.audit("test", "seed_event", "test:1", {"n": 1})
            led.close()
            info = maintenance.backup_ledger(settings)
            conn = sqlite3.connect(info["path"])
            conn.execute("UPDATE events SET details_json = '{\"tampered\": true}'")
            conn.commit()
            conn.close()

            with self.assertRaises(ValueError):
                maintenance.restore_ledger(settings, info["path"])
            led = Ledger(settings.ledger_path)
            try:
                self.assertEqual(led.get_meta("marker", ""), "original")
            finally:
                led.close()

    def test_restore_replaces_ledger_and_keeps_safety_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            led = Ledger(settings.ledger_path)
            led.set_meta("marker", "original")
            led.audit("test", "seed_event", "test:1", {"n": 1})
            led.close()
            info = maintenance.backup_ledger(settings)

            led = Ledger(settings.ledger_path)
            led.set_meta("marker", "changed")
            led.audit("test", "later_event", "test:2", {"n": 2})
            led.close()

            result = maintenance.restore_ledger(settings, info["path"], keep=5)
            self.assertTrue(result["audit_ok"])
            self.assertIn("pre-restore", result["safety_backup"])
            self.assertTrue(Path(result["safety_backup"]).is_file())
            led = Ledger(settings.ledger_path)
            try:
                self.assertEqual(led.get_meta("marker", ""), "original")
                actions = [row["action"] for row in led.rows("SELECT action FROM events ORDER BY id")]
                self.assertEqual(actions, ["seed_event"])
            finally:
                led.close()


class RetentionTest(unittest.TestCase):
    def _seed_versions(self, root: Path, names: list[str]) -> None:
        base = root / "state" / "versions"
        base.mkdir(parents=True, exist_ok=True)
        now = time.time()
        for index, name in enumerate(names):
            src = base / name / "src" / "molt"
            src.mkdir(parents=True, exist_ok=True)
            (src / "__init__.py").write_text("", encoding="utf-8")
            stamp = now - (len(names) - index) * 3600
            os.utime(base / name, (stamp, stamp))

    def test_plan_protects_meta_versions_and_prunes_old_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            root = Path(tmp)
            self._seed_versions(root, [f"v{i}" for i in range(1, 9)])

            led = Ledger(settings.ledger_path)
            led.set_meta("active_version", "v8")
            led.set_meta("previous_version", "v7")
            led.conn.execute(
                "INSERT INTO requirements(req_id, title, created_at, updated_at) VALUES('REQ-1', 'x', ?, ?)",
                (utcnow(), utcnow()),
            )
            old = "2026-01-01T00:00:00+00:00"
            recent = utcnow()
            led.conn.execute(
                "INSERT INTO tasks(id, requirement_id, title, status, created_at, updated_at)"
                " VALUES(5, 1, 'old merged', 'merged', ?, ?)",
                (old, old),
            )
            led.conn.execute(
                "INSERT INTO tasks(id, requirement_id, title, status, created_at, updated_at)"
                " VALUES(6, 1, 'old queued', 'queued', ?, ?)",
                (old, old),
            )
            led.conn.execute(
                "INSERT INTO tasks(id, requirement_id, title, status, created_at, updated_at)"
                " VALUES(7, 1, 'new merged', 'merged', ?, ?)",
                (recent, recent),
            )
            led.conn.commit()
            led.close()

            for name in ("task-5", "task-6", "task-7"):
                folder = root / "state" / "artifacts" / name
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "diff.txt").write_text("x", encoding="utf-8")
            wt = root / "state" / "worktrees" / "task-5"
            wt.mkdir(parents=True, exist_ok=True)
            (wt / "file.txt").write_text("x", encoding="utf-8")

            plan = maintenance.retention_plan(settings, keep_versions=2, artifact_ttl_days=14)
            removed_versions = sorted(item["name"] for item in plan["versions"]["remove"])
            self.assertEqual(removed_versions, [f"v{i}" for i in range(1, 7)])
            self.assertEqual(sorted(plan["versions"]["keep"]), ["v7", "v8"])
            self.assertEqual([a["name"] for a in plan["artifacts"]], ["task-5"])
            self.assertEqual(plan["worktrees"], ["task-5"])
            self.assertGreater(plan["reclaim_bytes"], 0)
            # planning must not delete anything
            self.assertTrue((root / "state" / "artifacts" / "task-5").is_dir())
            self.assertTrue((root / "state" / "versions" / "v1").is_dir())

            removed = maintenance.apply_retention(settings, plan)
            self.assertEqual(removed["errors"], [])
            self.assertFalse((root / "state" / "versions" / "v1").exists())
            self.assertTrue((root / "state" / "versions" / "v7").exists())
            self.assertFalse((root / "state" / "artifacts" / "task-5").exists())
            self.assertTrue((root / "state" / "artifacts" / "task-6").exists())
            self.assertTrue((root / "state" / "artifacts" / "task-7").exists())
            self.assertFalse(wt.exists())

    def test_cli_wires_backup_restore_retention_commands(self):
        from molt import __main__ as cli

        text = Path(cli.__file__).read_text(encoding="utf-8")
        for command in ('"backup"', '"restore"', '"retention"', "backup_ledger(", "restore_ledger(", "retention_plan("):
            self.assertIn(command, text)


if __name__ == "__main__":
    unittest.main()
