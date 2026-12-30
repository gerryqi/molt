"""Tests for the version changelog API (CHANGELOG.zh-CN.md section lookup)."""

import tempfile
import unittest
from pathlib import Path

from molt.api import _changelog_sections, get_version_changelog
from molt.config import Settings
from molt.ledger import Ledger

SAMPLE = """# 更新日志

## [未发布]

## [1.2.0] - 2026-12-24

### 新增
- 甲功能
  续行说明。

### 变更
- 乙调整

## [1.1.0] - 2026-12-24

### 新增
- 丙功能
"""


class ChangelogSectionsTest(unittest.TestCase):
    def test_splits_h2_sections(self):
        sections = _changelog_sections(SAMPLE)
        self.assertEqual(sorted(sections), ["1.1.0", "1.2.0", "未发布"])
        self.assertIn("甲功能", sections["1.2.0"])
        self.assertIn("续行说明", sections["1.2.0"])
        self.assertNotIn("丙功能", sections["1.2.0"])


class GetVersionChangelogTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "CHANGELOG.zh-CN.md").write_text(SAMPLE, encoding="utf-8")

    def _get(self, version: str) -> dict:
        return get_version_changelog(
            Settings(repo_root=self.root, ledger_path=str(self.root / "none.sqlite3")), version
        )

    def test_tag_v_prefix_maps_to_section(self):
        out = self._get("v1.2.0")
        self.assertTrue(out["found"])
        self.assertEqual(out["title"], "1.2.0")
        self.assertIn("乙调整", out["markdown"])

    def test_bare_version_also_matches(self):
        self.assertTrue(self._get("1.1.0")["found"])

    def test_deploy_tag_without_entry_not_found(self):
        out = self._get("v-REQ-20261229-0232-5-t88")
        self.assertFalse(out["found"])
        self.assertEqual(out["markdown"], "")
        self.assertEqual(out["version"], "v-REQ-20261229-0232-5-t88")

    def test_missing_file_returns_not_found(self):
        empty = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: empty.rmdir())
        out = get_version_changelog(Settings(repo_root=empty, ledger_path=str(self.root / "none2.sqlite3")), "1.2.0")
        self.assertFalse(out["found"])

    def test_deploy_tag_falls_back_to_ledger_events(self):
        settings = Settings(repo_root=self.root, ledger_path=str(self.root / "led.sqlite3"))
        led = Ledger(settings.ledger_path)
        led.add_requirement(
            {
                "req_id": "REQ-T-1",
                "title": "测试功能卡",
                "source": "manual",
                "source_url": "",
                "priority": "high",
                "status": "deployed",
                "md_path": "",
                "motivation": "动机说明文本",
                "acceptance": ["验收一", "验收二"],
                "change_points": ["点一"],
                "node_id": "F-002",
            }
        )
        led.audit("steward", "deploy_requested", "version:v-REQ-T-1-t9", {"req_id": "REQ-T-1", "commit": "abc1234567890def", "feature": "测试功能卡标题"})
        led.audit("anchor", "deploy_ok", "version:v-REQ-T-1-t9", {"previous": "v0", "req_id": "REQ-T-1"})
        led.close()
        out = get_version_changelog(settings, "v-REQ-T-1-t9")
        self.assertTrue(out["found"])
        self.assertEqual(out["source"], "ledger")
        self.assertEqual(out["title"], "测试功能卡标题")
        self.assertIn("REQ-T-1", out["markdown"])
        self.assertIn("动机说明文本", out["markdown"])
        self.assertIn("验收一", out["markdown"])

    def test_unknown_tag_still_not_found(self):
        settings = Settings(repo_root=self.root, ledger_path=str(self.root / "led2.sqlite3"))
        Ledger(settings.ledger_path).close()
        out = get_version_changelog(settings, "v0")
        self.assertFalse(out["found"])


if __name__ == "__main__":
    unittest.main()
