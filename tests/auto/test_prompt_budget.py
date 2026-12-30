"""Tests for the prompt budget helpers and historical-example trimming (0237-1 acceptance)."""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

_SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "src"))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from molt import planner, prompt_budget  # noqa: E402


class FakeLedger:
    def __init__(self, knowledge: list[dict]) -> None:
        self._knowledge = knowledge
        self.audits: list[tuple] = []

    def recent_knowledge(self, limit: int = 8) -> list[dict]:
        return list(self._knowledge)[:limit]

    def get_meta(self, key: str, default: str = "") -> str:
        return "v9" if key == "active_version" else default

    def audit(self, *args, **kwargs) -> None:
        self.audits.append((args, kwargs))

    def rows(self, *args, **kwargs) -> list:
        return []


class PromptBudgetTest(unittest.TestCase):
    def test_strip_code_blocks_removes_fences_and_test_lines(self):
        text = (
            "Useful note:\n"
            "```python\n"
            "def test_secret():\n"
            "    assert 1 == 1\n"
            "```\n"
            "Keep this line\n"
            "assert raw_value\n"
        )
        cleaned = prompt_budget.strip_code_blocks(text)
        self.assertIn("Useful note:", cleaned)
        self.assertIn("Keep this line", cleaned)
        self.assertNotIn("```", cleaned)
        self.assertNotIn("def test_", cleaned)
        self.assertNotIn("assert ", cleaned)

    def test_trim_examples_caps_count_chars_and_item_length(self):
        examples = [f"Example {i}: " + ("x" * 1000) for i in range(10)]
        trimmed = prompt_budget.trim_examples(examples, max_items=3, max_chars=2000)
        self.assertLessEqual(len(trimmed), 3)
        self.assertLessEqual(sum(len(item) for item in trimmed), 2000)
        self.assertTrue(all(len(item) <= prompt_budget.DEFAULT_ITEM_CHARS for item in trimmed))
        self.assertTrue(trimmed[0].startswith("Example 0:"))
        joined = "\n".join(trimmed)
        self.assertNotIn("Example 3:", joined)
        self.assertNotIn("Example 9:", joined)

    def test_trim_examples_strips_test_code_and_keeps_newest(self):
        examples = [
            "Newest lesson\n```python\ndef test_x():\n    assert True\n```\nend of note",
            "second lesson",
            "third lesson",
            "fourth lesson",
        ]
        trimmed = prompt_budget.trim_examples(examples, max_items=3, max_chars=2000)
        self.assertEqual(len(trimmed), 3)
        self.assertNotIn("def test_", trimmed[0])
        self.assertNotIn("assert", trimmed[0])
        self.assertIn("Newest lesson", trimmed[0])
        self.assertNotIn("fourth lesson", "\n".join(trimmed))

    def test_trim_examples_counted_reports_dropped(self):
        kept, dropped = prompt_budget.trim_examples_counted(
            ["a" * 900, "b" * 900, "c" * 900], max_items=5, max_chars=1000, item_chars=900
        )
        self.assertEqual(len(kept), 2)
        self.assertEqual(dropped, 1)
        self.assertEqual(sum(len(item) for item in kept), 1000)


class PlannerPromptBudgetWiringTest(unittest.TestCase):
    def test_build_user_prompt_trims_historical_knowledge(self):
        knowledge = [{"title": f"k{i}", "content": f"lesson {i} " + "y" * 500} for i in range(6)]
        prompt = planner.build_user_prompt(
            [], snapshot_text="", feature_tree_text="", recent_knowledge=knowledge, active_version="v9"
        )
        self.assertIn("lesson 0", prompt)
        self.assertIn("lesson 2", prompt)
        self.assertNotIn("lesson 3", prompt)
        self.assertNotIn("lesson 5", prompt)
        self.assertEqual(planner.LAST_PROMPT_BUDGET.get("knowledge_total"), 6)
        self.assertEqual(planner.LAST_PROMPT_BUDGET.get("knowledge_kept"), 3)
        self.assertEqual(planner.LAST_PROMPT_BUDGET.get("knowledge_dropped"), 3)

    def test_generate_requirements_logs_dropped_examples(self):
        knowledge = [{"title": f"k{i}", "content": f"lesson {i} " + "y" * 500} for i in range(6)]
        ledger = FakeLedger(knowledge)
        client = mock.Mock()
        client.complete_json.return_value = {"requirements": []}
        logs: list[str] = []
        items = [{"url": "https://example.test/x", "source": "github", "title": "t", "summary": "s"}]
        planner.generate_requirements(items, client, log=logs.append, ledger=ledger)
        self.assertEqual(client.complete_json.call_count, 1)
        prompt_text = client.complete_json.call_args[0][1]
        self.assertIn("经验记忆", prompt_text)
        self.assertIn("lesson 0", prompt_text)
        self.assertNotIn("lesson 5", prompt_text)
        self.assertTrue(any("dropped 3 historical knowledge example(s)" in line for line in logs))

    def test_generate_requirements_without_ledger_skips_knowledge(self):
        client = mock.Mock()
        client.complete_json.return_value = {"requirements": []}
        logs: list[str] = []
        items = [{"url": "https://example.test/x", "source": "github", "title": "t", "summary": "s"}]
        planner.generate_requirements(items, client, log=logs.append)
        self.assertEqual(client.complete_json.call_count, 1)
        self.assertIn("本轮新条目", client.complete_json.call_args[0][1])


if __name__ == "__main__":
    unittest.main()
