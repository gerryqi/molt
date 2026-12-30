import unittest

from molt import planner


class DedupeDraftsTest(unittest.TestCase):
    def test_empty_list(self):
        self.assertEqual(planner.dedupe_drafts([]), [])

    def test_duplicate_titles_case_and_whitespace(self):
        items = [
            {"title": "Hello World", "id": 1},
            {"title": "  hello   world  ", "id": 2},
            {"title": "HELLO WORLD", "id": 3},
            {"title": "Another Title", "id": 4},
            {"title": "another   title", "id": 5},
        ]
        result = planner.dedupe_drafts(items)
        self.assertEqual([item["id"] for item in result], [1, 4])

    def test_no_duplicates_order_preserved(self):
        items = [
            {"title": "Alpha", "id": 1},
            {"title": "Beta", "id": 2},
            {"title": "Gamma", "id": 3},
        ]
        result = planner.dedupe_drafts(items)
        self.assertEqual([item["id"] for item in result], [1, 2, 3])

    def test_first_occurrence_kept(self):
        items = [
            {"title": "  Same Title  ", "id": 10},
            {"title": "same title", "id": 20},
        ]
        result = planner.dedupe_drafts(items)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["id"], 10)


if __name__ == "__main__":
    unittest.main()
