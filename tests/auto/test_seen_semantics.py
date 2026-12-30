import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from molt import scout
from molt.ledger import Ledger


class FakeClient:
    def __init__(self, mode):
        self.mode = mode

    def complete_json(self, *args, **kwargs):
        if self.mode == "fail":
            raise RuntimeError("llm down")
        return {"requirements": []}

    def snapshot(self):
        return {}


class SeenSemanticsTest(unittest.TestCase):
    def _run(self, mode, ledger):
        item = {
            "external_id": "ext-1",
            "source": "arxiv",
            "title": "t",
            "url": "u",
            "summary": "s",
            "published": "",
        }
        settings = SimpleNamespace(
            ledger_path=Path(self.tmp) / "ledger.db",
            state_dir=Path(self.tmp) / "state",
            repo_root=Path(self.tmp),
            requirements_dir=Path(self.tmp) / "reqs",
        )
        with mock.patch.object(scout.seed, "load_seed", return_value={"mode": "test"}), \
                mock.patch.object(scout.seed, "ensure_seed_version", return_value="v0"), \
                mock.patch.object(scout.features, "sync", return_value=[]), \
                mock.patch.object(scout.features, "tree_text", return_value=""), \
                mock.patch.object(scout.sandbox, "set_activity", return_value=None):
            return scout.run_cycle(
                settings,
                ledger=ledger,
                client=FakeClient(mode),
                collect=lambda _s, _log: [item],
            )

    def test_failure_keeps_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.tmp = tmp
            ledger = Ledger(Path(tmp) / "ledger.db")
            try:
                summary = self._run("fail", ledger)
                self.assertTrue(summary["errors"])
                self.assertFalse(ledger.is_seen("ext-1"))
                self._run("fail", ledger)
                self.assertFalse(ledger.is_seen("ext-1"))
            finally:
                ledger.close()

    def test_success_marks_seen_even_empty_requirements(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.tmp = tmp
            ledger = Ledger(Path(tmp) / "ledger.db")
            try:
                self._run("ok", ledger)
                self.assertTrue(ledger.is_seen("ext-1"))
            finally:
                ledger.close()


if __name__ == "__main__":
    unittest.main()
