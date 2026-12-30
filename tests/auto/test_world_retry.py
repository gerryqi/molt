import unittest
import urllib.error
from unittest import mock

from molt import world


class WorldRetryTest(unittest.TestCase):
    def setUp(self):
        world.WORLD_ERROR_EVENTS.clear()

    def test_403_no_retry_and_records_event(self):
        calls = []

        def fake_get(url, headers=None, timeout=20):
            calls.append(url)
            raise urllib.error.HTTPError(url, 403, "Forbidden", None, None)

        with mock.patch.object(world, "_get", fake_get):
            with self.assertRaises(urllib.error.HTTPError):
                world.get_with_recovery("https://api.github.com/x", source="github")

        self.assertEqual(len(calls), 1)
        self.assertTrue(world.WORLD_ERROR_EVENTS)
        event = world.WORLD_ERROR_EVENTS[-1]
        self.assertIn("source", event)
        self.assertIn("status", event)
        self.assertEqual(event["source"], "github")
        self.assertEqual(event["status"], 403)

    def test_500_retries_once(self):
        calls = []

        def fake_get(url, headers=None, timeout=20):
            calls.append(url)
            raise urllib.error.HTTPError(url, 500, "Server Error", None, None)

        with mock.patch.object(world, "_get", fake_get):
            with self.assertRaises(urllib.error.HTTPError):
                world.get_with_recovery("https://export.arxiv.org/x", source="arxiv")

        self.assertEqual(len(calls), 2)
        self.assertEqual(world.WORLD_ERROR_EVENTS, [])


if __name__ == "__main__":
    unittest.main()
