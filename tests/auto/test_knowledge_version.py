import os
import sys
import unittest

_SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "src"))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from molt import planner, world  # noqa: E402


class PlannerKnowledgeFilterTest(unittest.TestCase):
    def test_excludes_stale_unrevalidated(self):
        entries = [
            {"title": "cur", "version": "v2", "revalidated": False, "content": "keep"},
            {"title": "stale", "version": "v1", "revalidated": False, "content": "drop"},
            {"title": "reval", "version": "v1", "revalidated": True, "content": "keep2"},
        ]
        kept = planner.filter_recent_knowledge(entries, active_version="v2")
        titles = [e["title"] for e in kept]
        self.assertEqual(titles, ["cur", "reval"])
        self.assertNotIn("stale", titles)

    def test_empty_version_kept(self):
        entries = [{"title": "legacy", "version": "", "revalidated": False}]
        kept = planner.filter_recent_knowledge(entries, active_version="v9")
        self.assertEqual(len(kept), 1)

    def test_prompt_injection_filters(self):
        entries = [
            {"title": "cur", "version": "v2", "content": "keep me"},
            {"title": "stale", "version": "v1", "content": "drop me"},
            {"title": "reval", "version": "v1", "revalidated": True, "content": "keep too"},
        ]
        prompt = planner.build_user_prompt(
            [],
            snapshot_text="",
            feature_tree_text="",
            recent_knowledge=entries,
            active_version="v2",
        )
        self.assertIn("keep me", prompt)
        self.assertIn("keep too", prompt)
        self.assertNotIn("drop me", prompt)


class WorldKnowledgeVersionTest(unittest.TestCase):
    def test_known_active_version(self):
        store = []
        rec = world.append_knowledge(store, {"title": "k"}, active_version="v42")
        self.assertEqual(rec["version"], "v42")
        self.assertEqual(store[0]["version"], "v42")

    def test_unknown_active_version(self):
        rec = world.build_knowledge_entry({"title": "k"}, active_version="")
        self.assertEqual(rec["version"], "")
        rec2 = world.build_knowledge_entry({"title": "k"})
        self.assertEqual(rec2["version"], "")


if __name__ == "__main__":
    unittest.main()
