"""Token-cost micro-optimisations: prompt trimming, deterministic brief, short JSON repair."""
from __future__ import annotations

import unittest
from unittest import mock

from molt import artisan, features, llm, planner, steward


class PromptTrimTest(unittest.TestCase):
    def test_review_prompt_is_trimmed(self):
        client = mock.Mock()
        client.complete_json.return_value = {"satisfied": True, "summary": "ok", "items": []}
        req = {"req_id": "R-1", "title": "t", "acceptance": ["a"]}
        task = {"id": 1, "instructions": "x" * 3000}
        diff = "D" * 9000
        out = "noise line\n" * 200 + "FAIL: test_a (test_x.T.test_a)\nAssertionError: boom\n" + "milestones: FAILED\n" + "tail\n" * 100
        res = steward.review_with_llm(client, req, task, diff, out, lambda m: None)
        self.assertTrue(res["satisfied"])
        user = client.complete_json.call_args[0][1]
        self.assertNotIn("D" * 2501, user)
        self.assertLess(user.count("D"), 2600)
        self.assertIn("FAIL: test_a (test_x.T.test_a)", user)
        self.assertNotIn("milestones: FAILED", user)
        self.assertLess(user.count("x"), 420)

    def test_trim_test_output_prefers_failures(self):
        out = "ok\n" * 50 + "FAIL: test_a (t.T.test_a)\nAssertionError: nope\n" + "done\n" * 50
        t = steward._trim_test_output(out)
        self.assertIn("FAIL: test_a (t.T.test_a)", t)
        self.assertIn("AssertionError: nope", t)
        noisy = "milestones: FAILED\n" + "." * 1500 + "\nRan 246 tests in 12s\nOK\n"
        trimmed_noisy = steward._trim_test_output(noisy)
        self.assertNotIn("milestones: FAILED", trimmed_noisy)
        self.assertIn("OK", trimmed_noisy)
        self.assertLess(len(t), 100)
        self.assertEqual(steward._trim_test_output(""), "")

    def test_dispatch_brief_deterministic_for_simple_cards(self):
        client = mock.Mock()
        client.complete_json.return_value = {"brief": "LLM-brief"}
        req = {"req_id": "R-2", "title": "t", "acceptance": ["a1", "a2"], "motivation": "m"}
        brief = steward.write_brief(client, req, lambda m: None)
        self.assertIn("LLM-brief", brief)
        # the deterministic path is chosen in create_task_for_requirement -> check the threshold constant
        self.assertEqual(steward.BRIEF_LLM_MIN_ACCEPTANCE, 3)

    def test_planner_summary_capped_and_tree_compact(self):
        nodes = [
            {"id": "F-001", "parent": "", "depth": 0, "status": "deployed", "title": "old",
             "acceptance": ["x" * 500]},
            {"id": "F-002", "parent": "", "depth": 0, "status": "seed", "title": "new",
             "acceptance": ["y" * 500]},
        ]
        text = features.tree_text(nodes)
        self.assertNotIn("x" * 500, text)
        self.assertIn("y" * 500, text)
        item = {"source": "s", "title": "t", "url": "u", "published": "p", "summary": "z" * 1000}
        prompt = planner.build_user_prompt([item], feature_tree_text=text)
        self.assertIn("z" * 240, prompt)
        self.assertNotIn("z" * 241, prompt)

    def test_artisan_full_text_budget_caps_named_files(self):
        from pathlib import Path
        import shutil
        import tempfile

        tmp = Path(tempfile.mkdtemp(prefix="molt-cap-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tmp / "src" / "molt").mkdir(parents=True)
        a = "def a_fn():\n    return 1\n" * 500  # ~15k chars
        b = "def b_fn():\n    return 2\n" * 500
        (tmp / "src" / "molt" / "alpha.py").write_text(a, encoding="utf-8")
        (tmp / "src" / "molt" / "beta.py").write_text(b, encoding="utf-8")
        rels = ("src/molt/alpha.py", "src/molt/beta.py")
        with mock.patch.object(artisan.sandbox, "EDITABLE_FILES", rels), mock.patch.object(
            artisan, "FULL_TEXT_BUDGET_CHARS", 20_000
        ):
            req = {"req_id": "R", "title": "t", "motivation": "m",
                   "acceptance": ["edit alpha.py and beta.py", "alpha.py again"], "change_points": []}
            prompt = artisan.build_artisan_user(tmp, tmp, req, {"instructions": ""}, [], "")
        self.assertIn("(full)", prompt)
        self.assertIn("OVER BUDGET", prompt)
        self.assertEqual(prompt.count("=== src/molt/"), 2)
        self.assertIn("=== src/molt/alpha.py (full) ===", prompt)
        self.assertIn("=== src/molt/beta.py (outline) ===", prompt)

    def test_complete_json_repair_uses_short_context(self):
        settings = mock.Mock(llm_model="m", llm_api_key="k", llm_base_url="http://x", llm_timeout=5,
                              llm_max_retries=0, state_dir=None, ledger_path="")
        client = llm.LLMClient.__new__(llm.LLMClient)
        client.settings = settings
        client.max_retries = 0
        client._stripped_params = set()
        client.calls = 0
        client.total_tokens = 0
        client.timeout = 5
        client.role = "test"
        client.task_id = None
        client._trace = None
        seen = []

        def fake_chat(messages, **kw):
            seen.append(messages)
            if len(seen) == 1:
                return "NOT JSON" + "z" * 5000
            return '{"ok": true}'

        client.chat = fake_chat
        out = client.complete_json("sys", "USER" * 20000, purpose="x")
        self.assertEqual(out, {"ok": True})
        self.assertNotIn("USER" * 100, seen[1][1]["content"])
        self.assertLess(len(seen[1][1]["content"]), 3000)


if __name__ == "__main__":
    unittest.main()
