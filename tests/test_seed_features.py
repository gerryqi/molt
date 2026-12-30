"""Tests for seed parsing/versioning, feature tree parsing/sync, and requirement->node linking."""

import tempfile
import unittest
from pathlib import Path

from molt import features, planner, seed
from molt.ledger import Ledger

SEED_TEXT = """# Demo 种子

mode: self
workspace: .
updated: 2026-12-23

## 目标

做一个自我迭代系统。

## 成功标准

- 能自动生成需求
- 能跑测试

## 红线

- 不许改内核

## 首批功能点

- F-001 根功能
"""

NODE_A = """# F-001 根功能

id: F-001
parent:
title: 根功能
status: deployed
deps:

## 验收标准

- 验收一
- 验收二
"""

NODE_B = """# F-002 子功能

id: F-002
parent: F-001
title: 子功能
status: building
deps: F-001

## 验收标准

- 子验收
"""


class TestSeed(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        (self.repo / "seed").mkdir()
        (self.repo / "seed" / "SEED.md").write_text(SEED_TEXT, encoding="utf-8")
        self.led = Ledger(str(self.repo / "ledger.sqlite"))

    def tearDown(self):
        self.led.close()
        self.tmp.cleanup()

    def test_parse_and_versioning(self):
        info = seed.load_seed(self.repo)
        self.assertTrue(info["present"])
        self.assertEqual(info["mode"], "self")
        self.assertEqual(info["goal"], "做一个自我迭代系统。")
        self.assertEqual(info["success_criteria"], ["能自动生成需求", "能跑测试"])
        self.assertEqual(info["red_lines"], ["不许改内核"])
        v1 = seed.ensure_seed_version(self.led, info)
        self.assertEqual(v1, 1)
        self.assertEqual(seed.ensure_seed_version(self.led, info), 1)  # unchanged -> same version
        (self.repo / "seed" / "SEED.md").write_text(SEED_TEXT.replace("能跑测试", "能跑测试并能部署"), encoding="utf-8")
        info2 = seed.load_seed(self.repo)
        self.assertEqual(seed.ensure_seed_version(self.led, info2), 2)
        self.assertEqual(len(self.led.list_seed_versions()), 2)
        self.assertEqual(self.led.get_seed_current()["workspace"], ".")


class TestFeatureTree(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        (self.repo / "features").mkdir()
        (self.repo / "features" / "F-001-root.md").write_text(NODE_A, encoding="utf-8")
        (self.repo / "features" / "F-002-child.md").write_text(NODE_B, encoding="utf-8")
        self.led = Ledger(str(self.repo / "ledger.sqlite"))

    def tearDown(self):
        self.led.close()
        self.tmp.cleanup()

    def test_load_ordered_and_sync(self):
        nodes = features.load_tree(self.repo)
        by_id = {n["id"]: n for n in nodes}
        self.assertEqual(by_id["F-001"]["status"], "deployed")
        self.assertEqual(by_id["F-002"]["parent"], "F-001")
        self.assertEqual(by_id["F-002"]["deps"], ["F-001"])
        self.assertEqual(by_id["F-001"]["acceptance"], ["验收一", "验收二"])
        ordered = features.ordered_tree(nodes)
        self.assertEqual([(n["id"], n["depth"]) for n in ordered], [("F-001", 0), ("F-002", 1)])
        features.sync(self.led, self.repo)
        cached = {n["node_id"]: n for n in self.led.list_feature_nodes()}
        self.assertEqual(cached["F-002"]["parent_id"], "F-001")
        self.assertEqual(cached["F-001"]["acceptance"], ["验收一", "验收二"])
        self.assertIn("F-001", features.tree_text(nodes))

    def test_requirement_node_link(self):
        req_id = self.led.add_requirement(
            {"req_id": "REQ-T-1", "title": "T", "acceptance": ["a"], "node_id": "F-002"}
        )
        self.assertTrue(req_id)
        row = [r for r in self.led.list_requirements() if r["req_id"] == "REQ-T-1"][0]
        self.assertEqual(row["node_id"], "F-002")
        self.led.set_requirement_node("REQ-T-1", "F-001")
        row = [r for r in self.led.list_requirements() if r["req_id"] == "REQ-T-1"][0]
        self.assertEqual(row["node_id"], "F-001")


class TestPlannerNodeField(unittest.TestCase):
    def test_prompt_and_draft_carry_node_id(self):
        prompt = planner.build_user_prompt(
            [{"source": "arxiv", "title": "T", "url": "http://x", "summary": "S"}],
            snapshot_text="",
            feature_tree_text="- F-001 [deployed] 根功能",
        )
        self.assertIn("功能树", prompt)
        self.assertIn("F-001", prompt)

        class FakeClient:
            def complete_json(self, system, user, **kwargs):
                return {
                    "requirements": [
                        {
                            "title": "Add node field",
                            "node_id": "F-001",
                            "source": "arxiv",
                            "source_url": "http://x",
                            "motivation": "m",
                            "acceptance": ["a1", "a2"],
                            "change_points": ["c"],
                            "priority": "high",
                        }
                    ]
                }

        drafts = planner.generate_requirements(
            [{"source": "arxiv", "title": "T", "url": "http://x", "summary": "S"}],
            FakeClient(),
            feature_tree_text="- F-001 [deployed] 根功能",
        )
        self.assertEqual(len(drafts), 1)
        self.assertEqual(drafts[0]["node_id"], "F-001")
        md = planner.render_markdown(drafts[0], "REQ-X-1")
        self.assertIn("- node: F-001", md)


if __name__ == "__main__":
    unittest.main()
