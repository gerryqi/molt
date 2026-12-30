import tempfile
import unittest
from pathlib import Path
from unittest import mock

from molt import world
from molt.recovery_store import RecoveryStore

EMPTY_FEED = b'<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"></feed>'


def _make_store(tmp: str):
    base = Path(tmp)
    for arg in (base / "recovery.json", str(base / "recovery.json")):
        try:
            return RecoveryStore(arg)
        except Exception:
            continue
    return RecoveryStore()


def _field(case, name):
    if isinstance(case, dict):
        return case.get(name)
    return getattr(case, name, None)


class RecoveryRecordingTests(unittest.TestCase):
    def test_double_failure_raises_and_records_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = _make_store(tmp)

            def always_fail(url, headers=None, timeout=20):
                raise ValueError("always boom")

            with mock.patch.object(world, "_get", side_effect=always_fail):
                with self.assertRaises(ValueError) as ctx:
                    world.get_with_recovery("http://example.invalid/a", store=store)
            self.assertIn("always boom", str(ctx.exception))
            self.assertEqual(store.find_by_step("world_http_get"), [])

    def test_first_success_records_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = _make_store(tmp)
            with mock.patch.object(world, "_get", return_value=b"ok") as patched:
                body = world.get_with_recovery("http://example.invalid/b", store=store)
            self.assertEqual(body, b"ok")
            self.assertEqual(patched.call_count, 1)
            self.assertEqual(store.find_by_step("world_http_get"), [])

    def test_retry_success_records_one_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = _make_store(tmp)
            calls = {"n": 0}

            def flaky(url, headers=None, timeout=20):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise ConnectionError("first boom")
                return b"payload"

            with mock.patch.object(world, "_get", side_effect=flaky):
                body = world.get_with_recovery("http://example.invalid/c", store=store)
            self.assertEqual(body, b"payload")
            self.assertEqual(calls["n"], 2)
            found = store.find_by_step("world_http_get")
            self.assertEqual(len(found), 1)
            self.assertEqual(_field(found[0], "retry_action"), "retry_once")
            self.assertIn("first boom", str(_field(found[0], "error")))
            self.assertEqual(_field(found[0], "task_id"), "world")

    def test_fetch_arxiv_uses_recovery_entry(self):
        with mock.patch.object(world, "get_with_recovery", return_value=EMPTY_FEED) as patched:
            world.fetch_arxiv(("all:test",))
        self.assertEqual(patched.call_count, 1)
