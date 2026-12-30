"""Tests for LLM truncation retries and Artisan retrying after a bad model call."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from molt import artisan
from molt.config import Settings
from molt.ledger import Ledger
from molt.llm import LLMClient, LLMError


class FakeLLM(LLMClient):
    def __init__(self, responses, max_retries=3):
        super().__init__(Settings(llm_api_key="test", llm_model="fake"), timeout=5, max_retries=max_retries)
        self.responses = list(responses)
        self.payloads = []

    def _post(self, payload):
        self.payloads.append(dict(payload))
        if not self.responses:
            raise AssertionError("unexpected extra LLM call")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _reply(content, finish="stop"):
    return {
        "choices": [{"message": {"content": content}, "finish_reason": finish}],
        "usage": {"total_tokens": 10},
    }


class TestLLMTruncation(unittest.TestCase):
    def test_truncated_output_retries_with_doubled_budget(self):
        llm = FakeLLM([_reply('{"requirements": [', finish="length"), _reply('{"requirements": []}')])
        raw = llm.chat([{"role": "user", "content": "hi"}], max_tokens=1000)
        self.assertEqual(raw, '{"requirements": []}')
        self.assertEqual(len(llm.payloads), 2)
        self.assertEqual(llm.payloads[0]["max_tokens"], 1000)
        self.assertEqual(llm.payloads[1]["max_tokens"], 2000)

    def test_budget_cap_and_final_error(self):
        llm = FakeLLM([_reply("", finish="length") for _ in range(4)], max_retries=3)
        with self.assertRaises(LLMError) as ctx:
            llm.chat([{"role": "user", "content": "hi"}], max_tokens=4000)
        self.assertIn("truncated", str(ctx.exception))
        self.assertEqual([p["max_tokens"] for p in llm.payloads], [4000, 8000, 12000, 12000])

    def test_complete_json_repairs_invalid_json_with_bigger_budget(self):
        llm = FakeLLM([_reply("not json at all"), _reply('{"ok": true}')])
        result = llm.complete_json("system", "user", max_tokens=1500)
        self.assertEqual(result, {"ok": True})
        self.assertEqual(len(llm.payloads), 2)
        self.assertEqual(llm.payloads[1]["max_tokens"], 3000)
        self.assertEqual(llm.payloads[1]["messages"][-1]["role"], "user")
        self.assertIn("shorter", llm.payloads[1]["messages"][-1]["content"])


class FlakyClient:
    """Raises LLMError on the first call, then returns a valid small candidate payload."""

    def __init__(self):
        self.calls = 0

    def complete_json(self, system, user, **kwargs):
        self.calls += 1
        if self.calls == 1:
            raise LLMError("output truncated (finish_reason=length)")
        return {
            "reflection": "ok",
            "edits": [{"path": "src/molt/planner.py", "find": "return 1", "replace": "return 2"}],
            "new_files": {
                "tests/auto/test_auto.py": "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n"
            },
        }


class TestArtisanRetry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "repo"
        (self.repo / "src" / "molt").mkdir(parents=True)
        (self.repo / "tests").mkdir(parents=True)
        (self.repo / "src" / "molt" / "planner.py").write_text("def value():\n    return 1\n", encoding="utf-8")
        (self.repo / "tests" / "test_base.py").write_text(
            "import unittest\n\n\nclass B(unittest.TestCase):\n    def test_b(self):\n        self.assertTrue(True)\n",
            encoding="utf-8",
        )
        subprocess.run(["git", "-C", str(self.repo), "init", "-b", "main"], capture_output=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.name", "T"], capture_output=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.email", "t@e.com"], capture_output=True)
        subprocess.run(["git", "-C", str(self.repo), "add", "-A"], capture_output=True)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-m", "base"], capture_output=True)
        self.state = Path(self.tmp.name) / "state"
        self.state.mkdir()
        self.settings = Settings(
            llm_base_url="http://x",
            llm_model="fake",
            llm_api_key="test",
            repo_root=self.repo,
            requirements_dir=Path(self.tmp.name) / "requirements",
            state_dir=self.state,
            ledger_path=str(self.state / "ledger.sqlite"),
        )
        self.led = Ledger(self.settings.ledger_path)
        req_id = self.led.add_requirement({"req_id": "REQ-T-1", "title": "t", "acceptance": ["a", "b"]})
        self.task_id = self.led.add_task(req_id, "t", "do it")
        self.task = self.led.claim_next_queued_task("artisan-test", lease_seconds=600)

    def tearDown(self):
        self.led.close()
        self.tmp.cleanup()

    def test_model_error_retries_second_attempt(self):
        client = FlakyClient()
        logs = []
        result = artisan.process_task(self.settings, self.repo, self.led, self.task, client, logs.append)
        self.assertEqual(result["status"], "done", logs)
        self.assertEqual(client.calls, 2)
        self.assertEqual((self.repo / "src" / "molt" / "planner.py").read_text(encoding="utf-8"), "def value():\n    return 1\n")
        row = self.led.list_tasks()[0]
        self.assertEqual(row["status"], "done")


if __name__ == "__main__":
    unittest.main()
