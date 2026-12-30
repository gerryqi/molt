"""Tests for the arXiv RSS world source and collect_world merge."""

import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from molt import world


RSS_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>cs.AI</title>
<item>
  <title>Paper One</title>
  <link>https://arxiv.org/abs/2612.04567v1</link>
  <description>arXiv:2612.04567v1 Announce Type: new
Abstract: """ + (b"x" * 3000) + b"""</description>
  <pubDate>Wed, 30 Dec 2026 00:00:00 -0500</pubDate>
</item>
</channel></rss>
"""


def _base(eid: str, source: str = "arxiv") -> dict:
    return {
        "external_id": eid,
        "source": source,
        "title": eid,
        "url": "",
        "summary": "s",
        "published": "",
    }


class ArxivRssSourceTests(unittest.TestCase):
    def test_fetch_arxiv_rss_parses_fields_and_truncates(self):
        with mock.patch.object(world, "_get", return_value=RSS_XML) as get:
            items = world.fetch_arxiv_rss(timeout=7, log=lambda _m: None)
        self.assertEqual(get.call_count, 1)
        self.assertEqual(self._arg_timeout(get), 7)
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(item["external_id"], "arxiv:2612.04567")
        self.assertEqual(item["source"], "arxiv")
        self.assertEqual(item["title"], "Paper One")
        self.assertEqual(item["url"], "https://arxiv.org/abs/2612.04567v1")
        self.assertEqual(item["version"], "v1")
        self.assertEqual(item["published"], "Wed, 30 Dec 2026 00:00:00 -0500")
        self.assertLessEqual(len(item["summary"]), 1200)

    @staticmethod
    def _arg_timeout(get_mock) -> int:
        call = get_mock.call_args
        if call.kwargs.get("timeout") is not None:
            return call.kwargs["timeout"]
        return call.args[1]

    def test_fetch_arxiv_rss_records_errors_and_returns_empty(self):
        before = int(world.WORLD_SOURCE_STATS["arxiv"]["errors"])
        with mock.patch.object(world, "_get", side_effect=RuntimeError("boom")):
            items = world.fetch_arxiv_rss(log=lambda _m: None)
        self.assertEqual(items, [])
        self.assertEqual(world.WORLD_SOURCE_STATS["arxiv"]["errors"], before + 1)

    def test_collect_world_merges_rss_and_dedupes_by_external_id(self):
        tmp = Path(tempfile.mkdtemp())
        settings = types.SimpleNamespace(
            state_dir=tmp,
            arxiv_queries=("cat:cs.AI",),
            github_watchlist=(),
            github_token="",
        )
        search = [_base("arxiv:2612.00001"), _base("arxiv:2612.04567")]
        rss = [_base("arxiv:2612.04567"), _base("arxiv:2612.09999")]
        with mock.patch.object(world, "fetch_arxiv", return_value=search), \
             mock.patch.object(world, "fetch_arxiv_rss", return_value=rss), \
             mock.patch.object(world, "fetch_github", return_value=[]):
            items = world.collect_world(settings, refresh_seconds=0, log=lambda _m: None)
        self.assertEqual(
            {i["external_id"] for i in items},
            {"arxiv:2612.00001", "arxiv:2612.04567", "arxiv:2612.09999"},
        )
        self.assertEqual(len(items), 3)


if __name__ == "__main__":
    unittest.main()
