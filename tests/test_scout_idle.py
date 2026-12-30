"""Scout idle backoff: consecutive empty cycles slow the poll down, fresh items reset it."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from molt import ledger, scout
from molt.config import Settings


class TestScoutIdleBackoff(unittest.TestCase):
    def test_interval_unchanged_until_streak_reaches_start(self):
        self.assertEqual(scout.idle_interval(300, 0), 300.0)
        self.assertEqual(scout.idle_interval(300, 2), 300.0)

    def test_interval_doubles_then_caps(self):
        self.assertEqual(scout.idle_interval(300, 3), 600.0)
        self.assertEqual(scout.idle_interval(300, 4), 1200.0)
        self.assertEqual(scout.idle_interval(300, 5), float(scout.MAX_IDLE_INTERVAL))
        self.assertEqual(scout.idle_interval(300, 99), float(scout.MAX_IDLE_INTERVAL))

    def test_default_scout_interval_is_two_hours(self):
        self.assertEqual(Settings().interval_seconds, 7200)
        self.assertEqual(scout.idle_interval(7200, 0), 7200.0)
        self.assertEqual(scout.idle_interval(7200, 5), 7200.0)
        with mock.patch.dict(os.environ, {"MOLT_SCOUT_INTERVAL_SECONDS": "7200"}):
            self.assertEqual(Settings.load().interval_seconds, 7200)
        with mock.patch.dict(os.environ, {"MOLT_SCOUT_INTERVAL_SECONDS": "900"}):
            self.assertEqual(Settings.load().interval_seconds, 900)

    def test_streak_increments_on_empty_cycles_and_resets_on_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            led = ledger.Ledger(str(Path(tmp) / "ledger.sqlite"))
            try:
                self.assertEqual(scout.update_idle_streak(led, 0), 1)
                self.assertEqual(scout.update_idle_streak(led, 0), 2)
                self.assertEqual(led.get_meta(scout.IDLE_STREAK_KEY, ""), "2")
                self.assertEqual(scout.update_idle_streak(led, 3), 0)
                self.assertEqual(led.get_meta(scout.IDLE_STREAK_KEY, ""), "0")
            finally:
                led.close()


if __name__ == "__main__":
    unittest.main()
