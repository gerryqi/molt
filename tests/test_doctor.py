"""Readiness checks (`molt doctor` / dashboard `/api/ready`) tests."""

import os
import tempfile
import unittest
from pathlib import Path

from molt import doctor, sandbox
from molt.config import Settings
from molt.ledger import Ledger


def make_settings(tmp: str) -> Settings:
    root = Path(tmp)
    (root / "state").mkdir(parents=True, exist_ok=True)
    return Settings(
        repo_root=root,
        state_dir=root / "state",
        ledger_path=str(root / "state" / "ledger.sqlite"),
        llm_api_key="test-key",
    )


def make_snapshot(root: Path, version: str) -> None:
    src = sandbox.version_src(root, version) / "molt"
    src.mkdir(parents=True, exist_ok=True)
    (src / "__init__.py").write_text("", encoding="utf-8")


class DoctorTest(unittest.TestCase):
    def test_ready_when_ledger_snapshot_and_heartbeats_are_healthy(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            root = Path(tmp)
            make_snapshot(root, "v1")
            led = Ledger(settings.ledger_path)
            try:
                led.set_meta("active_version", "v1")
                for role in doctor.ROLES:
                    sandbox.write_heartbeat(led, role, pid=os.getpid())
                checks = doctor.collect_checks(settings, ledger=led)
            finally:
                led.close()
            report = doctor.ready(checks)
            self.assertTrue(report["ok"], report["failed"])
            self.assertEqual(report["failed"], [])
            names = {c["name"] for c in checks}
            for expected in (
                "state_dir_writable",
                "ledger_integrity",
                "ledger_writable",
                "ledger_schema",
                "ledger_audit",
                "active_snapshot",
                "disk_free",
            ):
                self.assertIn(expected, names)

    def test_missing_snapshot_marks_not_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            led = Ledger(settings.ledger_path)
            try:
                led.set_meta("active_version", "v1")
                for role in doctor.ROLES:
                    sandbox.write_heartbeat(led, role, pid=os.getpid())
                checks = doctor.collect_checks(settings, ledger=led)
            finally:
                led.close()
            report = doctor.ready(checks)
            self.assertFalse(report["ok"])
            self.assertIn("active_snapshot", report["failed"])

    def test_broken_audit_chain_marks_not_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            led = Ledger(settings.ledger_path)
            led.set_meta("active_version", "v1")
            led.audit("test", "seed_event", "test:1", {"n": 1})
            led.conn.execute("UPDATE events SET details_json = '{\"tampered\": true}'")
            led.conn.commit()
            for role in doctor.ROLES:
                sandbox.write_heartbeat(led, role, pid=os.getpid())
            checks = doctor.collect_checks(settings, ledger=led)
            led.close()
            report = doctor.ready(checks)
            self.assertFalse(report["ok"])
            self.assertIn("ledger_audit", report["failed"])

    def test_halted_loop_makes_heartbeats_optional(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            root = Path(tmp)
            make_snapshot(root, "v1")
            led = Ledger(settings.ledger_path)
            led.set_meta("active_version", "v1")
            led.set_meta("molt_halted", "1")
            checks = doctor.collect_checks(settings, ledger=led)
            led.close()
            report = doctor.ready(checks)
            self.assertTrue(report["ok"], report["failed"])
            beat_checks = [c for c in checks if c["name"].startswith("heartbeat_")]
            self.assertTrue(all(not c["required"] for c in beat_checks))

    def test_running_loop_without_heartbeat_is_not_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            root = Path(tmp)
            make_snapshot(root, "v1")
            led = Ledger(settings.ledger_path)
            led.set_meta("active_version", "v1")
            checks = doctor.collect_checks(settings, ledger=led)
            led.close()
            report = doctor.ready(checks)
            self.assertFalse(report["ok"])
            self.assertIn("heartbeat_scout", report["failed"])

    def test_report_format_and_dashboard_wiring(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            root = Path(tmp)
            make_snapshot(root, "v1")
            led = Ledger(settings.ledger_path)
            led.set_meta("active_version", "v1")
            led.set_meta("molt_halted", "1")
            checks = doctor.collect_checks(settings, ledger=led)
            led.close()
            text = doctor.format_report(checks)
            self.assertIn("doctor: READY", text)
            self.assertIn("[OK", text)
            from molt import dashboard

            source = Path(dashboard.__file__).read_text(encoding="utf-8")
            self.assertIn("/api/ready", source)
            self.assertIn("doctor.ready()", source)
            from molt import __main__ as cli

            self.assertIn('"doctor"', Path(cli.__file__).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
