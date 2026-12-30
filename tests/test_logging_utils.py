"""Structured log formatting and daily log rotation tests."""

import io
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from molt.logging_utils import LOG_RETENTION_DAYS, format_line, make_log, rotate_log_files


class LoggingUtilsTest(unittest.TestCase):
    def test_format_line_shape(self):
        ts = datetime(2026, 12, 24, 13, 30, 0, tzinfo=timezone(timedelta(hours=8)))
        line = format_line("scout", "cycle done", timestamp=ts)
        self.assertEqual(line, "2026-12-24T13:30:00+08:00 INFO    [scout] cycle done")

    def test_make_log_prefixes_and_flushes(self):
        buf = io.StringIO()
        log = make_log("steward", stream=buf)
        log("reviewing task 7")
        out = buf.getvalue().strip()
        self.assertTrue(out.endswith("INFO    [steward] reviewing task 7"))
        self.assertRegex(out, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2} ")

    def test_rotate_log_files_rotates_deletes_and_keeps_current(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            scout = logs / "scout.log"
            scout.write_text("old line\n", encoding="utf-8")
            old_stamp = datetime(2026, 12, 23, 12, 0).timestamp()
            os.utime(scout, (old_stamp, old_stamp))
            steward = logs / "steward.log"
            steward.write_text("today\n", encoding="utf-8")
            cur_stamp = datetime(2026, 12, 24, 8, 0).timestamp()
            os.utime(steward, (cur_stamp, cur_stamp))
            stale_rotation = logs / "artisan.2026-11-01.log"
            stale_rotation.write_text("very old\n", encoding="utf-8")
            recent_rotation = logs / "anchor.2026-12-23.log"
            recent_rotation.write_text("yesterday\n", encoding="utf-8")

            today = date(2026, 12, 24)
            changed = rotate_log_files(logs, keep_days=14, today=today)
            self.assertTrue((logs / "scout.2026-12-23.log").is_file())
            self.assertFalse(scout.exists())
            self.assertTrue(steward.exists())
            self.assertFalse(stale_rotation.exists())
            self.assertTrue(recent_rotation.exists())
            self.assertIn("scout.2026-12-23.log", changed)
            self.assertIn("removed:artisan.2026-11-01.log", changed)
            # second run is a no-op
            self.assertEqual(rotate_log_files(logs, keep_days=14, today=today), [])

    def test_retention_constant_and_cli_wiring(self):
        self.assertEqual(LOG_RETENTION_DAYS, 14)
        from molt import __main__ as cli

        text = Path(cli.__file__).read_text(encoding="utf-8")
        self.assertIn("make_log(args.command)", text)
        from molt import anchor

        self.assertIn("rotate_log_files", Path(anchor.__file__).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
