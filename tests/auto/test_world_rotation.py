"""Test arxiv query rotation: max_queries limits per-round calls, consecutive rounds cover different queries."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from molt import world


def _make_atom_response(query: str) -> bytes:
    """Return minimal valid Atom XML with one entry."""
    return (
        b'<?xml version="1.0" encoding="UTF-8"?>\n'
        b'<feed xmlns="http://www.w3.org/2005/Atom">\n'
        b'<entry><id>http://arxiv.org/abs/2401.00001</id>'
        b'<title>Mock paper</title><published>2024-01-01T00:00:00Z</published>'
        b'<summary>stub</summary></entry>\n'
        b'</feed>\n'
    )


class TestArxivRotation(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        # Reset cooldown
        world._ARXIV_COOLDOWN_UNTIL = 0.0

    def _call_fetch(self, queries, max_queries=2, mock_fn=None):
        """Call fetch_arxiv with mocked _get, return (items, call_urls)."""
        call_urls = []

        def fake_get(url, headers=None, timeout=20):
            call_urls.append(url)
            return _make_atom_response(url)

        with patch.object(world, "_get", side_effect=fake_get):
            items = world.fetch_arxiv(
                queries,
                per_query=5,
                log=lambda m: None,
                state_dir=self.tmp,
                max_queries=max_queries,
            )
        return items, call_urls

    def test_max_queries_limits_calls(self):
        """With max_queries=2, each round makes at most 2 search calls."""
        queries = ("q1", "q2", "q3", "q4", "q5")
        _, urls_round1 = self._call_fetch(queries, max_queries=2)
        self.assertLessEqual(len(urls_round1), 2)

    def test_two_rounds_cover_different_queries(self):
        """Consecutive rounds with max_queries=2 should cover different query terms."""
        queries = ("alpha", "beta", "gamma", "delta", "epsilon")
        _, urls_round1 = self._call_fetch(queries, max_queries=2)
        _, urls_round2 = self._call_fetch(queries, max_queries=2)
        # Extract query text from URLs to verify different coverage
        def extract_queries(url_list):
            result = set()
            for u in url_list:
                # query param contains search_query=...
                if "search_query=" in u:
                    import urllib.parse
                    parsed = urllib.parse.parse_qs(urllib.parse.urlparse(u).query)
                    sq = parsed.get("search_query", [""])[0]
                    result.add(sq.split(")")[0].strip("(") if "(" in sq else sq)
            return result

        r1_terms = extract_queries(urls_round1)
        r2_terms = extract_queries(urls_round2)
        # They should not be identical (different slices)
        self.assertNotEqual(r1_terms, r2_terms)

    def test_rotation_persistence(self):
        """world_rotation.json stores last_index after execution."""
        queries = ("x1", "x2", "x3", "x4")
        self._call_fetch(queries, max_queries=2)
        rotation_file = self.tmp / "world_rotation.json"
        self.assertTrue(rotation_file.exists())
        data = json.loads(rotation_file.read_text(encoding="utf-8"))
        self.assertIn("last_index", data)
        self.assertEqual(data["last_index"], 2)  # advanced by 2 executed

    def test_max_queries_none_preserves_all(self):
        """When max_queries is None, all queries execute (backward compatible)."""
        queries = ("a", "b", "c")
        _, urls = self._call_fetch(queries, max_queries=None)
        self.assertEqual(len(urls), 3)

    def test_skipped_queries_do_not_advance(self):
        """If all queries are skipped (cooldown), rotation index stays at 0."""
        world._ARXIV_COOLDOWN_UNTIL = world.time.time() + 9999
        queries = ("s1", "s2", "s3")
        with patch.object(world, "_get", return_value=_make_atom_response("")):
            world.fetch_arxiv(
                queries,
                per_query=5,
                log=lambda m: None,
                state_dir=self.tmp,
                max_queries=2,
            )
        world._ARXIV_COOLDOWN_UNTIL = 0.0
        rotation_file = self.tmp / "world_rotation.json"
        if rotation_file.exists():
            data = json.loads(rotation_file.read_text(encoding="utf-8"))
            # No successful executions, index should remain 0
            self.assertEqual(data["last_index"], 0)


if __name__ == "__main__":
    unittest.main()