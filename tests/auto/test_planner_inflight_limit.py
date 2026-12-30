import tempfile
import unittest
from pathlib import Path

from molt import planner
from molt.ledger import Ledger


class _FakeClient:
    def __init__(self, drafts):
        self._drafts = drafts

    def complete_json(self, *args, **kwargs):
        return {"requirements": self._drafts}

    def snapshot(self):
        return {}


def _draft(title, node_id, url):
    return {
        "title": title,
        "node_id": node_id,
        "source": "arxiv",
        "source_url": url,
        "motivation": "测试在途需求上限。",
        "acceptance": ["可验证一", "可验证二"],
        "change_points": ["src/molt/planner.py"],
        "priority": "medium",
    }


class PlannerInflightLimitTest(unittest.TestCase):
    def test_blocks_node_with_two_inflight_proposed_requirements(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(Path(tmp) / "ledger.db")
            try:
                for idx in (1, 2):
                    ledger.add_requirement(
                        {
                            "req_id": f"REQ-TEST-{idx}",
                            "title": f"已存在需求 {idx}",
                            "source": "arxiv",
                            "source_url": "https://example.org/existing",
                            "priority": "medium",
                            "status": "proposed",
                            "md_path": "",
                            "motivation": "已有",
                            "acceptance": ["a", "b"],
                            "change_points": [],
                            "node_id": "F-002",
                        }
                    )
                items = [
                    {
                        "source": "arxiv",
                        "url": "https://example.org/f002",
                        "title": "inspiration f002",
                        "summary": "summary f002",
                    },
                    {
                        "source": "arxiv",
                        "url": "https://example.org/f001",
                        "title": "inspiration f001",
                        "summary": "summary f001",
                    },
                ]
                drafts = [
                    _draft("节点二需求", "F-002", "https://example.org/f002"),
                    _draft("节点一需求", "F-001", "https://example.org/f001"),
                ]

                result = planner.generate_requirements(
                    items, _FakeClient(drafts), ledger=ledger
                )

                self.assertEqual([r["node_id"] for r in result], ["F-001"])
                rejected = [e for e in planner.LAST_REJECTED if e.get("node_id") == "F-002"]
                self.assertEqual(len(rejected), 1)
                self.assertIn("inflight_node_limit", rejected[0]["reasons"])
                self.assertFalse(
                    any(e.get("node_id") == "F-001" for e in planner.LAST_REJECTED)
                )
            finally:
                ledger.close()


if __name__ == "__main__":
    unittest.main()
