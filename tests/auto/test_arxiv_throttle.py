import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from molt import world


XML = (
    '<feed xmlns="http://www.w3.org/2005/Atom">'
    "<entry>"
    "<id>http://arxiv.org/abs/2401.00001v1</id>"
    "<title>Test Title</title>"
    "<published>2025-01-02T00:00:00Z</published>"
    "<summary>Test Summary</summary>"
    "</entry>"
    "</feed>"
).encode("utf-8")


class TestArxivThrottle(unittest.TestCase):
    def setUp(self):
        self._old_stats = world.WORLD_SOURCE_STATS
        self._old_cooldown = world._ARXIV_COOLDOWN_UNTIL
        world.WORLD_SOURCE_STATS = {
            "arxiv": {"count": 0, "errors": 0},
            "github": {"count": 0, "errors": 0},
        }
        world._ARXIV_COOLDOWN_UNTIL = 0.0
        self.tmp = tempfile.TemporaryDirectory()
        self.state_dir = Path(self.tmp.name)

    def tearDown(self):
        world.WORLD_SOURCE_STATS = self._old_stats
        world._ARXIV_COOLDOWN_UNTIL = self._old_cooldown
        self.tmp.cleanup()

    def test_adjacent_queries_sleep_two_seconds(self):
        with mock.patch.object(world, "_get", return_value=XML), mock.patch.object(
            world.time, "sleep"
        ) as sleep_mock:
            items = world.fetch_arxiv(("q1", "q2"), per_query=1, state_dir=self.state_dir)
        self.assertEqual(len(items), 2)
        self.assertEqual(sleep_mock.call_count, 1)
        sleep_mock.assert_any_call(2)

    def test_429_marks_cooldown_skips_and_keeps_cursor(self):
        cursor_path = self.state_dir / "world_cursors.json"
        original = '{"q2": "202501010000"}'
        cursor_path.write_text(original, encoding="utf-8")
        err1 = urllib.error.HTTPError("https://export.arxiv.org/api/query", 429, "Too Many", {}, None)
        err2 = urllib.error.HTTPError("https://export.arxiv.org/api/query", 429, "Too Many", {}, None)
        with mock.patch.object(world, "_get", side_effect=[err1, err2]) as get_mock, mock.patch.object(
            world.time, "sleep"
        ):
            items = world.fetch_arxiv(("q1", "q2"), per_query=1, state_dir=self.state_dir)
        self.assertEqual(items, [])
        self.assertEqual(get_mock.call_count, 2)
        self.assertEqual(world.WORLD_SOURCE_STATS["arxiv"]["errors"], 1)
        self.assertEqual(world.WORLD_SOURCE_STATS["arxiv"]["throttled"], 1)
        self.assertGreater(world._ARXIV_COOLDOWN_UNTIL, time.time())
        self.assertEqual(cursor_path.read_text(encoding="utf-8"), original)

    def test_skip_without_stats_does_not_raise(self):
        world._ARXIV_COOLDOWN_UNTIL = time.time() + 100
        world.WORLD_SOURCE_STATS = None
        with mock.patch.object(world, "_get") as get_mock:
            items = world.fetch_arxiv(("q1",), per_query=1, state_dir=self.state_dir)
        self.assertEqual(items, [])
        get_mock.assert_not_called()

    def test_recovers_after_cooldown(self):
        world._ARXIV_COOLDOWN_UNTIL = time.time() - 1
        with mock.patch.object(world, "_get", return_value=XML), mock.patch.object(
            world.time, "sleep"
        ):
            items = world.fetch_arxiv(("q1",), per_query=1, state_dir=self.state_dir)
        self.assertEqual(len(items), 1)
        cursor_path = self.state_dir / "world_cursors.json"
        self.assertIn("q1", cursor_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
