"""World-supply plan A: fetch/consume decoupling via a TTL'd world cache.

One real sweep per refresh window; restarts and fast cycles serve the cache
without touching the network or the daily source budget. A sweep where no HTTP
request actually executed (all budget/cooldown skips) must NOT be cached, so
the next cycle can retry.
"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from molt import world
from molt.config import Settings


def _item(eid: str, source: str = "arxiv") -> dict:
    return {
        "external_id": eid,
        "source": source,
        "title": f"t-{eid}",
        "url": "",
        "summary": "s",
        "published": "",
    }


def _net_fetch(items):
    """Mock fetcher that also records a real HTTP attempt (cache-eligibility flag)."""

    def _f(*a, **k):
        world._mark_executed()
        return list(items)

    return _f


def _skip_fetch():
    """Mock fetcher representing budget/cooldown skip: returns nothing, no network."""

    def _f(*a, **k):
        return []

    return _f


class TestWorldCache(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.settings = Settings(state_dir=Path(self._tmp.name), repo_root=Path(self._tmp.name))

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_first_sweep_fetches_and_caches(self) -> None:
        with mock.patch.object(world, "fetch_arxiv", _net_fetch([_item("a1")])), \
             mock.patch.object(world, "fetch_github", _net_fetch([_item("g1", "github")])), \
             mock.patch.object(world, "fetch_arxiv_rss", _skip_fetch()):
            items = world.collect_world(self.settings, refresh_seconds=3600, now=1000.0)
        self.assertEqual({i["external_id"] for i in items}, {"a1", "g1"})
        self.assertTrue((Path(self._tmp.name) / "world_cache.json").exists())

    def test_second_call_serves_cache_without_network(self) -> None:
        with mock.patch.object(world, "fetch_arxiv", _net_fetch([_item("a1")])), \
             mock.patch.object(world, "fetch_github", _skip_fetch()), \
             mock.patch.object(world, "fetch_arxiv_rss", _skip_fetch()):
            world.collect_world(self.settings, refresh_seconds=3600, now=1000.0)

        def _boom(*a, **k):
            raise AssertionError("network must not be used on cache hit")

        with mock.patch.object(world, "fetch_arxiv", _boom), mock.patch.object(world, "fetch_github", _boom), \
             mock.patch.object(world, "fetch_arxiv_rss", _boom):
            items = world.collect_world(self.settings, refresh_seconds=3600, now=4599.0)
        self.assertEqual([i["external_id"] for i in items], ["a1"])

    def test_expired_cache_triggers_refetch(self) -> None:
        with mock.patch.object(world, "fetch_arxiv", _net_fetch([_item("a1")]),
                               ), mock.patch.object(world, "fetch_github", _skip_fetch()), \
             mock.patch.object(world, "fetch_arxiv_rss", _skip_fetch()):
            world.collect_world(self.settings, refresh_seconds=60, now=1000.0)
        with mock.patch.object(world, "fetch_arxiv", _net_fetch([_item("a2")]),
                               ), mock.patch.object(world, "fetch_github", _skip_fetch()), \
             mock.patch.object(world, "fetch_arxiv_rss", _skip_fetch()):
            items = world.collect_world(self.settings, refresh_seconds=60, now=1061.0)
        self.assertIn("a2", {i["external_id"] for i in items})

    def test_zero_network_sweep_is_not_cached(self) -> None:
        with mock.patch.object(world, "fetch_arxiv", _skip_fetch()), \
             mock.patch.object(world, "fetch_github", _skip_fetch()), \
             mock.patch.object(world, "fetch_arxiv_rss", _skip_fetch()):
            items = world.collect_world(self.settings, refresh_seconds=3600, now=1000.0)
        self.assertEqual(items, [])
        self.assertFalse((Path(self._tmp.name) / "world_cache.json").exists())
        with mock.patch.object(world, "fetch_arxiv", _net_fetch([_item("a1")]),
                               ), mock.patch.object(world, "fetch_github", _skip_fetch()), \
             mock.patch.object(world, "fetch_arxiv_rss", _skip_fetch()):
            items = world.collect_world(self.settings, refresh_seconds=3600, now=1100.0)
        self.assertEqual([i["external_id"] for i in items], ["a1"])

    def test_refresh_seconds_zero_disables_cache(self) -> None:
        calls = []

        def _counting(*a, **k):
            calls.append(1)
            return [_item("a1")]

        with mock.patch.object(world, "fetch_arxiv", _counting), \
             mock.patch.object(world, "fetch_github", _skip_fetch()), \
             mock.patch.object(world, "fetch_arxiv_rss", _skip_fetch()):
            world.collect_world(self.settings, refresh_seconds=0, now=1000.0)
            world.collect_world(self.settings, refresh_seconds=0, now=1001.0)
        self.assertEqual(len(calls), 2)


class TestFeedInbox(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.state = Path(self._tmp.name)
        self.settings = Settings(state_dir=self.state, repo_root=self.state)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_append_and_consume_once(self) -> None:
        depth = world.append_feed_item(self.state, _item("op:1", "operator"))
        self.assertEqual(depth, 1)
        with mock.patch.object(world, "fetch_arxiv", _skip_fetch()), \
             mock.patch.object(world, "fetch_github", _skip_fetch()), \
             mock.patch.object(world, "fetch_arxiv_rss", _skip_fetch()):
            items = world.collect_world(self.settings, refresh_seconds=3600, now=1000.0)
        self.assertEqual([i["external_id"] for i in items], ["op:1"])
        with mock.patch.object(world, "fetch_arxiv", _skip_fetch()), \
             mock.patch.object(world, "fetch_github", _skip_fetch()), \
             mock.patch.object(world, "fetch_arxiv_rss", _skip_fetch()):
            items = world.collect_world(self.settings, refresh_seconds=3600, now=1001.0)
        self.assertNotIn("op:1", {i["external_id"] for i in items})

    def test_feed_survives_cache_hit(self) -> None:
        with mock.patch.object(world, "fetch_arxiv", _net_fetch([_item("a1")]),
                               ), mock.patch.object(world, "fetch_github", _skip_fetch()), \
             mock.patch.object(world, "fetch_arxiv_rss", _skip_fetch()):
            world.collect_world(self.settings, refresh_seconds=3600, now=1000.0)
        world.append_feed_item(self.state, _item("op:9", "operator"))
        with mock.patch.object(world, "fetch_arxiv", _boom_fetch(),
                               ), mock.patch.object(world, "fetch_github", _boom_fetch()), \
             mock.patch.object(world, "fetch_arxiv_rss", _boom_fetch()):
            items = world.collect_world(self.settings, refresh_seconds=3600, now=1001.0)
        self.assertEqual({i["external_id"] for i in items}, {"a1", "op:9"})

    def test_feed_queue_is_capped_and_deduped(self) -> None:
        for i in range(world._FEED_LIMIT + 10):
            world.append_feed_item(self.state, _item(f"op:{i}", "operator"))
        import json as _json
        rows = _json.loads((self.state / "world_feed.json").read_text(encoding="utf-8"))["items"]
        self.assertEqual(len(rows), world._FEED_LIMIT)
        self.assertEqual(rows[-1]["external_id"], f"op:{world._FEED_LIMIT + 9}")
        # exact duplicate content does not grow the queue
        depth = world.append_feed_item(self.state, _item(f"op:{world._FEED_LIMIT + 9}", "operator"))
        self.assertEqual(depth, world._FEED_LIMIT)


def _boom_fetch():
    def _f(*a, **k):
        raise AssertionError("network must not be used on cache hit")

    return _f


if __name__ == "__main__":
    unittest.main()
