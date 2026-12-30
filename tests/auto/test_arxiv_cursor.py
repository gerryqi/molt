import json
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from molt import world

ATOM = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<feed xmlns="http://www.w3.org/2005/Atom">'
    "<entry>"
    "<id>http://arxiv.org/abs/2401.12345v1</id>"
    "<title>Paper</title>"
    "<summary>Summary</summary>"
    "<published>2024-01-15T12:00:00Z</published>"
    "</entry>"
    "</feed>"
).encode("utf-8")


def _lower_bound(url):
    qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    sq = qs.get("search_query", [""])[0]
    marker = "submittedDate:["
    start = sq.find(marker)
    if start == -1:
        return None
    rest = sq[start + len(marker):]
    return rest.split(" TO")[0]


class ArxivCursorTest(unittest.TestCase):
    def test_cursor_window_and_persist(self):
        urls = []

        def fake_get(url, headers=None, timeout=20):
            urls.append(url)
            return ATOM

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            with mock.patch.object(world, "_get", side_effect=fake_get):
                world.fetch_arxiv(("cat:cs.AI",), state_dir=state)
                cursor_file = state / "world_cursors.json"
                self.assertTrue(cursor_file.is_file())
                stored = json.loads(cursor_file.read_text(encoding="utf-8"))
                self.assertEqual(stored.get("cat:cs.AI"), "202401151200")
                world.fetch_arxiv(("cat:cs.AI",), state_dir=state)
        self.assertEqual(len(urls), 2)
        self.assertIn("submittedDate", urls[0])
        self.assertIn("max_results=20", urls[0])
        self.assertEqual(_lower_bound(urls[1]), stored.get("cat:cs.AI"))

    def test_bad_cursor_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            (state / "world_cursors.json").write_text("{not valid json", encoding="utf-8")
            urls = []

            def fake_get(url, headers=None, timeout=20):
                urls.append(url)
                return ATOM

            with mock.patch.object(world, "_get", side_effect=fake_get):
                items = world.fetch_arxiv(("cat:cs.AI",), state_dir=state)
            self.assertEqual(len(urls), 1)
            self.assertIn("submittedDate", urls[0])
            self.assertTrue(items)

    def test_write_failure_does_not_raise(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "notadir"
            blocker.write_text("x", encoding="utf-8")
            urls = []

            def fake_get(url, headers=None, timeout=20):
                urls.append(url)
                return ATOM

            with mock.patch.object(world, "_get", side_effect=fake_get):
                items = world.fetch_arxiv(("cat:cs.AI",), state_dir=blocker)
            self.assertTrue(items)
            self.assertEqual(len(urls), 1)


if __name__ == "__main__":
    unittest.main()
