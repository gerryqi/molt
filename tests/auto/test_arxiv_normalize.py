"""Offline tests for arXiv external_id normalization."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from molt import world
from molt.ledger import Ledger


ATOM_TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>{raw_id}</id>
    <title>Paper {label}</title>
    <summary>Abstract {label}</summary>
    <published>2026-12-24T00:00:00Z</published>
  </entry>
</feed>
"""


class ArxivNormalizeTest(unittest.TestCase):
    def _fetch_one(self, raw_id: str, label: str):
        xml = ATOM_TEMPLATE.format(raw_id=raw_id, label=label).encode("utf-8")
        with mock.patch.object(world, "_get", return_value=xml):
            items = world.fetch_arxiv(("all:molt",), per_query=1)
        self.assertEqual(len(items), 1)
        return items[0]

    def test_versions_normalize_and_ledger_seen(self):
        v1 = self._fetch_one("http://arxiv.org/abs/2612.36177v1", "v1")
        v2 = self._fetch_one("http://arxiv.org/abs/2612.36177v2", "v2")

        self.assertEqual(v1["external_id"], "arxiv:2612.36177")
        self.assertEqual(v2["external_id"], "arxiv:2612.36177")
        self.assertEqual(v1["version"], "v1")
        self.assertEqual(v2["version"], "v2")
        self.assertEqual(v1["url"], "http://arxiv.org/abs/2612.36177v1")
        self.assertEqual(v2["url"], "http://arxiv.org/abs/2612.36177v2")

        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(Path(tmp) / "ledger.db")
            try:
                ledger.mark_seen([v1["external_id"]])
                self.assertTrue(ledger.is_seen(v1["external_id"]))
                self.assertTrue(ledger.is_seen(v2["external_id"]))
            finally:
                ledger.close()


if __name__ == "__main__":
    unittest.main()
