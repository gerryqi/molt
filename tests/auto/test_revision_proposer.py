import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from molt import revision_proposer


def _case(
    task_id,
    failure_kind="选择错误",
    failed_step="选择工具",
    error="选错工具",
    retry_action="改选另一个工具",
):
    return {
        "task_id": task_id,
        "failure_kind": failure_kind,
        "failed_step": failed_step,
        "error": error,
        "retry_action": retry_action,
    }


class TestRevisionProposer(unittest.TestCase):
    def test_only_selection_error_cases_generate_proposal(self):
        cases = [
            _case("t1"),
            _case("t2", failure_kind="其他错误"),
        ]
        proposal = revision_proposer.propose_skill_revision(
            cases,
            gate=lambda p: True,
            writer=lambda p: None,
        )
        self.assertIsNotNone(proposal)
        self.assertEqual(proposal["count"], 1)
        self.assertEqual(proposal["revisions"][0]["source_task_id"], "t1")

    def test_gate_reject_does_not_write(self):
        writes = []
        proposal = revision_proposer.propose_skill_revision(
            [_case("t1")],
            gate=lambda p: False,
            writer=lambda p: writes.append(p),
        )
        self.assertIsNone(proposal)
        self.assertEqual(writes, [])

    def test_gate_pass_writes(self):
        writes = []
        proposal = revision_proposer.propose_skill_revision(
            [_case("t1")],
            gate=lambda p: {"passed": True},
            writer=lambda p: writes.append(p),
        )
        self.assertIsNotNone(proposal)
        self.assertEqual(len(writes), 1)
        self.assertEqual(writes[0], proposal)

    def test_no_matching_cases_returns_none(self):
        writes = []
        proposal = revision_proposer.propose_skill_revision(
            [],
            gate=lambda p: True,
            writer=lambda p: writes.append(p),
        )
        self.assertIsNone(proposal)
        self.assertEqual(writes, [])


if __name__ == "__main__":
    unittest.main()
