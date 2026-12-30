import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from molt import scout, world
from molt.ledger import Ledger


class CycleDiagnosticsTest(unittest.TestCase):
    def test_github_errors_and_arxiv_count(self):
        settings = types.SimpleNamespace(
            arxiv_queries=("cat:cs.AI",),
            github_watchlist=("owner/repo",),
            github_token="",
            state_dir=Path(tempfile.mkdtemp()),
        )
        xml = (
            b'<?xml version="1.0"?>'
            b'<feed xmlns="http://www.w3.org/2005/Atom">'
            b'<entry><id>http://arxiv.org/abs/2401.00001v1</id>'
            b'<title>T</title><summary>s</summary>'
            b'<published>2024-01-01T00:00:00Z</published></entry></feed>'
        )

        def fake_get(url, headers=None, timeout=20):
            if "github" in url:
                raise RuntimeError("boom")
            return xml

        with mock.patch.object(world, "_get", side_effect=fake_get):
            world.collect_world(settings, log=lambda _m: None)

        self.assertGreaterEqual(world.WORLD_SOURCE_STATS["github"]["errors"], 1)
        self.assertGreaterEqual(world.WORLD_SOURCE_STATS["arxiv"]["count"], 1)

    def test_cycle_done_details_fields(self):
        tmp = Path(tempfile.mkdtemp())
        settings = types.SimpleNamespace(
            ledger_path=tmp / "ledger.sqlite",
            state_dir=tmp,
            repo_root=tmp,
            requirements_dir=tmp / "reqs",
            github_token="",
            github_watchlist=(),
            arxiv_queries=(),
            interval_seconds=1,
        )
        captured = []
        led = Ledger(settings.ledger_path)

        def fake_audit(actor, kind, target, details=None):
            captured.append((kind, details or {}))

        led.audit = fake_audit
        dummy_client = types.SimpleNamespace(snapshot=lambda: {})
        with mock.patch.object(scout.seed, "load_seed", return_value={"mode": "test"}), \
                mock.patch.object(scout.seed, "ensure_seed_version", return_value=1), \
                mock.patch.object(scout.features, "sync", return_value=[]), \
                mock.patch.object(scout.features, "tree_text", return_value=""):
            scout.run_cycle(
                settings,
                ledger=led,
                client=dummy_client,
                collect=lambda s, log: [],
                log=lambda _m: None,
            )
        led.close()

        details = None
        for kind, d in captured:
            if kind == "cycle_done":
                details = d
        self.assertIsNotNone(details)
        self.assertIsInstance(details.get("llm_called"), bool)
        self.assertIsInstance(details.get("dropped_by_rules"), int)
        self.assertIsInstance(details.get("per_source"), dict)


if __name__ == "__main__":
    unittest.main()
