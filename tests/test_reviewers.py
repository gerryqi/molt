"""F-021 independent second-opinion reviewer."""

from __future__ import annotations

import unittest

from molt import reviewers

REQ = {"req_id": "REQ-2", "title": "T", "acceptance": ["a1", "a2"]}
TASK = {"id": 7, "title": "task"}


class _Client:
    def __init__(self, payload=None, boom=False):
        self.payload = payload
        self.boom = boom
        self.calls: list[dict] = []
        self.bound: list[dict] = []

    def bind(self, **kwargs):
        self.bound.append(kwargs)

    def complete_json(self, system, user, **kwargs):
        self.calls.append({"system": system, "user": user, **kwargs})
        if self.boom:
            raise RuntimeError("boom")
        return self.payload


class BuildUserTest(unittest.TestCase):
    def test_user_prompt_carries_acceptance_diff_and_test_tail(self):
        text = reviewers.build_user(REQ, TASK, "diff-body", "x" * 5000 + "TAIL")
        self.assertIn("a1", text)
        self.assertIn("diff-body", text)
        self.assertIn("TAIL", text)

    def test_long_diff_is_truncated(self):
        text = reviewers.build_user(REQ, TASK, "D" * (reviewers.MAX_DIFF_CHARS + 100), "ok")
        self.assertIn("D" * reviewers.MAX_DIFF_CHARS, text)
        self.assertNotIn("D" * (reviewers.MAX_DIFF_CHARS + 1), text)


class SecondOpinionTest(unittest.TestCase):
    def test_agreement_returns_available_and_satisfied(self):
        client = _Client({"satisfied": True, "summary": "无问题", "concerns": []})
        out = reviewers.second_opinion(client, REQ, TASK, "diff", "ok")
        self.assertTrue(out["available"])
        self.assertTrue(out["satisfied"])
        self.assertEqual(out["concerns"], [])
        self.assertEqual(client.calls[0]["purpose"], "second_opinion")
        self.assertEqual(client.bound[0]["task_id"], 7)

    def test_concerns_make_it_reject(self):
        client = _Client({"satisfied": False, "summary": "断言被弱化", "concerns": ["删了断言", "吞异常"]})
        out = reviewers.second_opinion(client, REQ, TASK, "diff", "ok")
        self.assertTrue(out["available"])
        self.assertFalse(out["satisfied"])
        self.assertEqual(out["concerns"], ["删了断言", "吞异常"])

    def test_client_error_is_unavailable_not_a_block(self):
        logs: list[str] = []
        out = reviewers.second_opinion(_Client(boom=True), REQ, TASK, "diff", "ok", logs.append)
        self.assertFalse(out["available"])
        self.assertEqual(out["summary"], "second opinion unavailable")
        self.assertTrue(any("second opinion unavailable" in line for line in logs))

    def test_malformed_answer_is_unavailable(self):
        out = reviewers.second_opinion(_Client({"summary": "no boolean"}), REQ, TASK, "diff", "ok")
        self.assertFalse(out["available"])
        self.assertEqual(out["summary"], "second opinion malformed")


if __name__ == "__main__":
    unittest.main()
