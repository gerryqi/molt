"""B-09 MILESTONES <-> ledger consistency verification tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from molt.ledger import SCHEMA_VERSION, Ledger

import importlib.util

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_milestones.py"
SPEC = importlib.util.spec_from_file_location("verify_milestones", SCRIPT)
assert SPEC and SPEC.loader
verify_milestones = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verify_milestones)


class VerifyMilestonesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.ledger_path = self.root / "ledger.sqlite"
        led = Ledger(str(self.ledger_path))
        now = "2026-12-24T10:00:00+00:00"
        try:
            led.set_meta("active_version", "vTEST-ACTIVE")
            reqs = [("REQ-1", "deployed"), ("REQ-2", "deployed"), ("REQ-3", "split"), ("REQ-4", "blocked")]
            for req_id, status in reqs:
                led.conn.execute(
                    "INSERT INTO requirements(req_id, title, status, created_at, updated_at) VALUES(?, ?, ?, ?, ?)",
                    (req_id, req_id, status, now, now),
                )
            tasks = [("merged", 2), ("rejected", 1), ("failed", 3), ("superseded", 1)]
            for status, count in tasks:
                for index in range(count):
                    led.conn.execute(
                        "INSERT INTO tasks(requirement_id, title, status, created_at, updated_at) VALUES(1, ?, ?, ?, ?)",
                        (f"{status}-{index}", status, now, now),
                    )
            for index in range(5):
                led.add_knowledge(f"knowledge body {index}", kind="lesson", source="system")
            led.verify_audit()
            led.close()
        except Exception:
            led.close()
            raise
        self.text = self._doc()

    def _doc(
        self,
        *,
        reqs: str = "2 deployed / 1 split / 1 blocked",
        tasks: str = "2 merged / 1 rejected / 3 failed / 1 superseded",
        knowledge: int = 5,
        active: str = "vTEST-ACTIVE",
        schema: int = SCHEMA_VERSION,
        drop_section: str = "",
        drop_row: str = "",
    ) -> str:
        lines = [
            "# MILESTONES",
            "",
            "## 0. 当前基线硬数字（2026-12-24）",
            "",
            f"- active version：`{active}`；previous：`vPREV`",
            f"- 需求：{reqs}；待办 0；知识：{knowledge} 条",
            f"- 任务：{tasks}",
            f"- `verify_audit = True`；ledger `PRAGMA user_version = {schema}`；",
            "",
            "## 1. P0–P6 总览",
            "",
            "| 阶段 | 主题 | 状态 | 完成度 | 证据 |",
            "|---|---|---|---|---|",
        ]
        for index in range(7):
            lines.append(f"| P{index} | subject | ✅ | 100% | evidence |")
        lines += [
            "",
            "## 2. 逐阶段明细",
            "",
            "detail",
            "",
            "## 3. 已知坑",
            "",
            "pitfall",
            "",
            "## 4. 下一步队列",
            "",
            "queue",
            "",
            "## 5. 变更记录",
            "",
            "log",
            "",
        ]
        text = "\n".join(lines)
        if drop_section:
            text = text.replace(drop_section, "## removed")
        if drop_row:
            text = text.replace(drop_row, "| PX | hidden |")
        return text

    def _check(self, text: str) -> dict:
        path = self.root / "MILESTONES.md"
        path.write_text(text, encoding="utf-8")
        return verify_milestones.check(path, self.ledger_path)

    def test_matching_doc_passes(self):
        result = self._check(self.text)
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual(result["active_version"], "vTEST-ACTIVE")
        self.assertEqual(result["ledger_counts"]["knowledge"], 5)

    def test_ledger_mismatches_are_reported(self):
        result = self._check(self._doc(reqs="5 deployed / 1 split / 0 blocked"))
        self.assertFalse(result["ok"])
        self.assertTrue(any("requirements mismatch" in item for item in result["problems"]))
        result = self._check(self._doc(tasks="3 merged / 1 rejected / 3 failed / 1 superseded"))
        self.assertFalse(result["ok"])
        self.assertTrue(any("tasks mismatch" in item for item in result["problems"]))
        result = self._check(self._doc(knowledge=99))
        self.assertFalse(result["ok"])
        self.assertTrue(any("knowledge mismatch" in item for item in result["problems"]))
        result = self._check(self._doc(active="vWRONG"))
        self.assertFalse(result["ok"])
        self.assertTrue(any("active version mismatch" in item for item in result["problems"]))
        result = self._check(self._doc(schema=3))
        self.assertFalse(result["ok"])
        self.assertTrue(any("schema version mismatch" in item for item in result["problems"]))

    def test_structure_checks(self):
        result = self._check(self._doc(drop_section="## 3. 已知坑"))
        self.assertFalse(result["ok"])
        self.assertTrue(any("missing section ## 3." in item for item in result["problems"]))
        result = self._check(self._doc(drop_row="| P2 | subject | ✅ | 100% | evidence |"))
        self.assertFalse(result["ok"])
        self.assertTrue(any("missing overview row | P2 |" in item for item in result["problems"]))

    def test_cli_exit_codes(self):
        good = self.root / "good.md"
        good.write_text(self.text, encoding="utf-8")
        self.assertEqual(verify_milestones.main(["--milestones", str(good), "--ledger", str(self.ledger_path)]), 0)
        bad = self.root / "bad.md"
        bad.write_text(self._doc(knowledge=0), encoding="utf-8")
        self.assertEqual(verify_milestones.main(["--milestones", str(bad), "--ledger", str(self.ledger_path)]), 1)


if __name__ == "__main__":
    unittest.main()
