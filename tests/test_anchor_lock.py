"""Anchor single-instance lock, graceful shutdown and signal handling tests."""

import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from molt import anchor
from molt.config import Settings
from molt.ledger import Ledger


def make_settings(tmp: str) -> Settings:
    root = Path(tmp)
    (root / "state").mkdir(parents=True, exist_ok=True)
    (root / "src" / "molt").mkdir(parents=True, exist_ok=True)
    (root / "src" / "molt" / "__init__.py").write_text("", encoding="utf-8")
    return Settings(
        repo_root=root,
        state_dir=root / "state",
        ledger_path=str(root / "state" / "ledger.sqlite"),
    )


def sleep_child() -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])


class AnchorLockTest(unittest.TestCase):
    def test_acquire_writes_pid_and_release_removes(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / "state" / "anchor.lock"
            ok, holder = anchor.acquire_anchor_lock(lock, pid=12345)
            self.assertTrue(ok)
            self.assertIsNone(holder)
            data = anchor.read_anchor_lock(lock)
            self.assertEqual(data["pid"], 12345)
            self.assertIn("started_at", data)
            self.assertTrue(anchor.release_anchor_lock(lock, pid=12345))
            self.assertFalse(lock.exists())

    def test_live_foreign_lock_blocks_and_stale_lock_is_taken_over(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / "anchor.lock"
            child = sleep_child()
            try:
                self.assertTrue(anchor._pid_alive(child.pid))
                ok, _holder = anchor.acquire_anchor_lock(lock, pid=child.pid)
                self.assertTrue(ok)
                ok2, holder2 = anchor.acquire_anchor_lock(lock, pid=os.getpid())
                self.assertFalse(ok2)
                self.assertEqual(holder2["pid"], child.pid)
                # foreign pid cannot release the lock
                self.assertFalse(anchor.release_anchor_lock(lock, pid=os.getpid()))
                self.assertTrue(lock.exists())
                self.assertTrue(anchor.release_anchor_lock(lock, pid=child.pid))
            finally:
                child.terminate()
                child.wait(timeout=10)
            # stale holder (dead pid) is taken over
            lock.write_text('{"pid": 999999, "started_at": "2026-01-01T00:00:00+00:00"}', encoding="utf-8")
            ok3, holder3 = anchor.acquire_anchor_lock(lock, pid=os.getpid())
            self.assertTrue(ok3)
            self.assertEqual(holder3["pid"], 999999)

    def test_run_forever_exits_when_another_anchor_is_alive(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            child = sleep_child()
            logs: list[str] = []
            try:
                lock = Path(settings.state_dir) / anchor.LOCK_FILENAME
                ok, _ = anchor.acquire_anchor_lock(lock, pid=child.pid)
                self.assertTrue(ok)
                a = anchor.Anchor(settings, log=logs.append)
                a.run_forever(interval=0.01, max_loops=1)
                self.assertTrue(lock.exists())
                self.assertEqual(anchor.read_anchor_lock(lock)["pid"], child.pid)
                self.assertTrue(any("already running" in line for line in logs))
                self.assertEqual(a.children, {role: None for role in anchor.ROLES})
            finally:
                child.terminate()
                child.wait(timeout=10)

    def test_run_forever_acquires_lock_runs_loop_then_shuts_down(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            logs: list[str] = []
            lock = Path(settings.state_dir) / anchor.LOCK_FILENAME
            with mock.patch.object(anchor.Anchor, "ensure_running", lambda self: None), mock.patch.object(
                anchor.Anchor, "check_health", lambda self: None
            ):
                a = anchor.Anchor(settings, log=logs.append)
                a.run_forever(interval=0.01, max_loops=1)
            self.assertFalse(lock.exists())
            self.assertTrue(any("started pid=" in line for line in logs))
            self.assertTrue(any("shutdown complete" in line for line in logs))
            led = Ledger(settings.ledger_path)
            try:
                self.assertEqual(led.get_meta("active_version", ""), "v0")
                actions = [row["action"] for row in led.rows("SELECT action FROM events ORDER BY id")]
                self.assertIn("shutdown", actions)
                shutdown_rows = led.rows("SELECT * FROM events WHERE action = 'shutdown'")
                self.assertEqual(shutdown_rows[0]["actor"], "anchor")
                self.assertTrue(led.verify_audit())
            finally:
                led.close()

    def test_signal_and_shutdown_idempotency(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = make_settings(tmp)
            logs: list[str] = []
            a = anchor.Anchor(settings, log=logs.append)
            a._handle_signal(signal.SIGINT, None)
            self.assertTrue(a.stop_requested)
            self.assertEqual(a._stop_reason, "signal")
            a.shutdown()
            a.shutdown("again")
            rows = a.led.rows("SELECT * FROM events WHERE action = 'shutdown'")
            self.assertEqual(len(rows), 1)
            self.assertEqual(a.children, {role: None for role in anchor.ROLES})
            a.led.close()


if __name__ == "__main__":
    unittest.main()
