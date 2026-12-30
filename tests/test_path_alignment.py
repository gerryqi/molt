"""Tests that the writable-path rule is shared by Scout, Steward, Artisan and requirement cards."""

import tempfile
import unittest
from pathlib import Path

from molt import artisan, planner, sandbox, steward
from molt.config import Settings
from molt.ledger import Ledger


class TestPathAlignment(unittest.TestCase):
    def test_path_rule_text_is_explicit(self):
        text = sandbox.PATH_RULE_TEXT
        for editable in sandbox.EDITABLE_FILES:
            self.assertIn(editable, text)
        self.assertIn("tests/auto/test_*.py", text)
        self.assertIn("evaluation/", text)
        self.assertIn("docs/", text)

    def test_all_prompts_include_path_rule(self):
        rule = sandbox.PATH_RULE_TEXT
        self.assertIn(rule, planner.PLANNER_SYSTEM)
        self.assertIn(rule, steward.STEWARD_PLAN_SYSTEM)
        self.assertIn(rule, steward.STEWARD_SPLIT_SYSTEM)
        self.assertIn(rule, steward.STEWARD_REVIEW_SYSTEM)
        self.assertIn(rule, artisan.ARTISAN_SYSTEM)

    def test_requirement_markdown_has_path_rule(self):
        md = planner.render_markdown({"title": "T", "acceptance": ["a"], "change_points": []}, "REQ-P")
        self.assertIn("路径红线", md)
        self.assertIn("tests/auto/test_*.py", md)

    def test_split_prompt_and_review_prompt_carry_rule(self):
        seen = []

        class Capture:
            def complete_json(self, system, user, **kwargs):
                seen.append((system, user))
                return {"steps": [{"title": "t", "acceptance": ["a"], "change_points": ["c"]}], "satisfied": True, "summary": "ok"}

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            state = repo / "state"
            state.mkdir()
            settings = Settings(
                llm_base_url="http://x",
                llm_model="fake",
                llm_api_key="t",
                repo_root=repo,
                requirements_dir=repo / "requirements",
                state_dir=state,
                ledger_path=str(state / "ledger.sqlite"),
            )
            led = Ledger(settings.ledger_path)
            try:
                led.add_requirement(
                    {
                        "req_id": "REQ-R",
                        "title": "t",
                        "source": "arxiv",
                        "acceptance": ["a1", "a2", "a3"],
                        "change_points": ["c1"],
                    }
                )
                req = [r for r in led.list_requirements() if r["req_id"] == "REQ-R"][0]
                steward.split_requirement(settings, repo, led, req, Capture(), lambda _m: None)
                steward.review_with_llm(
                    Capture(),
                    {"req_id": "REQ-R", "title": "t", "acceptance": ["a"]},
                    {"instructions": "do"},
                    "diff",
                    "tests ok",
                    lambda _m: None,
                )
            finally:
                led.close()
        self.assertEqual(len(seen), 2)
        self.assertIn(sandbox.PATH_RULE_TEXT, seen[0][1])
        self.assertIn(sandbox.PATH_RULE_TEXT, seen[1][1])
        self.assertIn("路径规则", seen[1][0])


if __name__ == "__main__":
    unittest.main()
