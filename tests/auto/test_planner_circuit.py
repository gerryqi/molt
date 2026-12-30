"""连续部署失败熔断的自动测试。"""

import unittest

from molt import planner


class FakeLedger:
    def __init__(self, events):
        self.events = list(events)


class FakeClient:
    def __init__(self, payload):
        self.payload = payload

    def complete_json(self, *args, **kwargs):
        return self.payload


ITEM = {
    "external_id": "arxiv:test-1",
    "source": "arxiv",
    "title": "测试条目",
    "url": "https://arxiv.org/abs/test-1",
    "summary": "摘要",
    "published": "2024-01-01T00:00:00Z",
}


def _draft_payload():
    return {
        "requirements": [
            {
                "title": "一个测试需求",
                "node_id": "",
                "source": "arxiv",
                "source_url": ITEM["url"],
                "motivation": "动机",
                "acceptance": ["验收一", "验收二"],
                "change_points": ["改动一"],
                "priority": "medium",
            }
        ]
    }


class CircuitBreakerTest(unittest.TestCase):
    def test_two_consecutive_failures_open_circuit(self):
        ledger = FakeLedger(
            [
                {"kind": "deploy_ok"},
                {"kind": "deploy_failed"},
                {"kind": "deploy_failed"},
            ]
        )
        client = FakeClient(_draft_payload())
        result = planner.generate_requirements([ITEM], client, ledger=ledger)
        self.assertEqual(result, [])
        self.assertTrue(
            any(isinstance(e, dict) and e.get("kind") == "circuit_open" for e in ledger.events)
        )

    def test_failure_followed_by_ok_generates(self):
        ledger = FakeLedger([{"kind": "deploy_failed"}, {"kind": "deploy_ok"}])
        client = FakeClient(_draft_payload())
        result = planner.generate_requirements([ITEM], client, ledger=ledger)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["title"], "一个测试需求")

    def test_reset_by_deploy_ok_after_open(self):
        ledger = FakeLedger(
            [
                {"kind": "deploy_ok"},
                {"kind": "deploy_failed"},
                {"kind": "deploy_failed"},
            ]
        )
        client = FakeClient(_draft_payload())
        self.assertEqual(planner.generate_requirements([ITEM], client, ledger=ledger), [])
        ledger.events.append({"kind": "deploy_ok"})
        result = planner.generate_requirements([ITEM], client, ledger=ledger)
        self.assertEqual(len(result), 1)

    def test_reset_by_circuit_reset(self):
        ledger = FakeLedger([{"kind": "deploy_failed"}, {"kind": "deploy_failed"}])
        client = FakeClient(_draft_payload())
        self.assertEqual(planner.generate_requirements([ITEM], client, ledger=ledger), [])
        ledger.events.append({"kind": "circuit_reset"})
        result = planner.generate_requirements([ITEM], client, ledger=ledger)
        self.assertEqual(len(result), 1)


if __name__ == "__main__":
    unittest.main()
