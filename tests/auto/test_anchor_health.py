"""Tests for src/molt/anchor_health.check_anchor_health."""

import unittest

from molt.anchor_health import check_anchor_health


class TestCheckAnchorHealth(unittest.TestCase):

    def test_expired_returns_false(self):
        """Version anchor older than now - ttl => unhealthy (False)."""
        version = "1000"
        now = 2000.0
        ttl = 500.0
        self.assertFalse(check_anchor_health(version, now, ttl))

    def test_within_window_returns_true(self):
        """Version anchor within the health window => healthy (True)."""
        version = "1000"
        now = 1200.0
        ttl = 500.0
        self.assertTrue(check_anchor_health(version, now, ttl))

    def test_exact_boundary_returns_true(self):
        """now - anchor == ttl is still healthy (not strictly greater)."""
        version = "1000"
        now = 1500.0
        ttl = 500.0
        self.assertTrue(check_anchor_health(version, now, ttl))

    def test_unparseable_version_returns_false(self):
        """Non-integer version string is considered unhealthy."""
        self.assertFalse(check_anchor_health("not_a_number", 1000.0, 500.0))

    def test_empty_version_returns_false(self):
        """Empty string version is unhealthy."""
        self.assertFalse(check_anchor_health("", 1000.0, 500.0))


if __name__ == "__main__":
    unittest.main()
