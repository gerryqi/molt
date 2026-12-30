"""Tests for scout-level cross-batch title dedup pre-filter."""

import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from molt.scout import is_title_in_deployed, scan_batch


class TestIsTitleInDeployed(unittest.TestCase):
    def test_hit_case_insensitive(self):
        self.assertTrue(is_title_in_deployed("Feature A", {"feature a", "Feature B"}))

    def test_hit_exact(self):
        self.assertTrue(is_title_in_deployed("Deploy Fix", {"Deploy Fix"}))

    def test_miss(self):
        self.assertFalse(is_title_in_deployed("Brand New", {"feature a", "Feature B"}))

    def test_empty_title(self):
        self.assertFalse(is_title_in_deployed("", {"something"}))

    def test_empty_deployed(self):
        self.assertFalse(is_title_in_deployed("Anything", set()))

    def test_whitespace_normalization(self):
        self.assertTrue(is_title_in_deployed("  Feature   A  ", {"feature a"}))


class TestScanBatch(unittest.TestCase):
    def test_duplicate_title_skipped(self):
        items = [
            {"title": "Feature A", "external_id": "1"},
            {"title": "New Thing", "external_id": "2"},
        ]
        deployed = {"feature a"}
        result = scan_batch(items, deployed)
        titles = [i["title"] for i in result["items"]]
        self.assertNotIn("Feature A", titles)
        self.assertIn("New Thing", titles)
        self.assertGreaterEqual(result["skipped_count"], 1)

    def test_no_deployed_keeps_all(self):
        items = [{"title": "X", "external_id": "1"}, {"title": "Y", "external_id": "2"}]
        result = scan_batch(items, set())
        self.assertEqual(len(result["items"]), 2)
        self.assertEqual(result["skipped_count"], 0)

    def test_none_deployed_keeps_all(self):
        items = [{"title": "Z", "external_id": "1"}]
        result = scan_batch(items, None)
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["skipped_count"], 0)

    def test_multiple_duplicates(self):
        items = [
            {"title": "A", "external_id": "1"},
            {"title": "B", "external_id": "2"},
            {"title": "C", "external_id": "3"},
        ]
        deployed = {"a", "c"}
        result = scan_batch(items, deployed)
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["items"][0]["title"], "B")
        self.assertEqual(result["skipped_count"], 2)

    def test_empty_items(self):
        result = scan_batch([], {"anything"})
        self.assertEqual(result["items"], [])
        self.assertEqual(result["skipped_count"], 0)


if __name__ == "__main__":
    unittest.main()
