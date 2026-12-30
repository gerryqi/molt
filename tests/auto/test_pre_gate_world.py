"""Tests for pre_gate_check with world parameter and gate_result integration."""
import unittest
from unittest.mock import patch, MagicMock
from src.molt.planner import pre_gate_check, generate_requirements


class FakeWorld:
    """Minimal world stub with query_failure_patterns."""
    def __init__(self, patterns=None):
        self._patterns = patterns or []

    def query_failure_patterns(self, category):
        return [p for p in self._patterns if p.get("category") == category]


class TestPreGateCheckWorld(unittest.TestCase):
    """Verify pre_gate_check uses world.query_failure_patterns for matching."""

    def test_blocked_by_structural_feature(self):
        world = FakeWorld([
            {"category": "review_rejected", "structural_features": ["large refactor"], "keywords": []},
        ])
        task = {"title": "Large Refactor needed", "motivation": "do a large refactor", "acceptance": [], "change_points": []}
        ok, reason = pre_gate_check(task, world)
        self.assertFalse(ok)
        self.assertIn("structural_feature", reason)

    def test_blocked_by_keyword(self):
        world = FakeWorld([
            {"category": "review_rejected", "structural_features": [], "keywords": ["cross-module"]},
        ])
        task = {"title": "cross-module approach", "motivation": "", "acceptance": [], "change_points": []}
        ok, reason = pre_gate_check(task, world)
        self.assertFalse(ok)
        self.assertIn("keyword", reason)

    def test_pass_when_no_match(self):
        world = FakeWorld([
            {"category": "review_rejected", "structural_features": ["large refactor"], "keywords": []},
        ])
        task = {"title": "small tweak", "motivation": "minor", "acceptance": [], "change_points": []}
        ok, reason = pre_gate_check(task, world)
        self.assertTrue(ok)
        self.assertIsNone(reason)

    def test_pass_when_world_none(self):
        task = {"title": "any", "motivation": "", "acceptance": [], "change_points": []}
        ok, reason = pre_gate_check(task, None)
        self.assertTrue(ok)

    def test_pass_when_no_query_fn(self):
        class BadWorld:
            pass
        task = {"title": "x", "motivation": "", "acceptance": [], "change_points": []}
        ok, reason = pre_gate_check(task, BadWorld())
        self.assertTrue(ok)

    def test_world_exception_returns_pass(self):
        class BrokenWorld:
            def query_failure_patterns(self, cat):
                raise RuntimeError("db error")
        task = {"title": "x", "motivation": "", "acceptance": [], "change_points": []}
        ok, reason = pre_gate_check(task, BrokenWorld())
        self.assertTrue(ok)


class TestGateResultIntegration(unittest.TestCase):
    """Verify gate_result is written into task metadata by generate_requirements."""

    @patch("src.molt.planner._circuit_open", return_value=False)
    @patch("src.molt.planner.internal_tasks.filter_items", side_effect=lambda x: x)
    @patch("src.molt.planner.review_gate.check_task", return_value=(True, None))
    @patch("src.molt.planner.validate_draft", return_value=True)
    @patch("src.molt.planner._collect_defined_symbols", return_value=set())
    @patch("src.molt.planner._extract_named_symbols", return_value=[])
    @patch("src.molt.planner._size_over_limit", return_value=False)
    @patch("src.molt.planner._path_rule_reasons", return_value=[])
    @patch("src.molt.planner.build_user_prompt", return_value="prompt")
    @patch("src.molt.planner._inflight_proposed_count", return_value=0)
    @patch("src.molt.planner.internal_tasks.is_internal", return_value=False)
    def test_gate_result_written_on_pass(self, *args):
        client = MagicMock()
        client.complete_json.return_value = {"requirements": [{
            "title": "Test task", "node_id": "", "source": "world",
            "source_url": "", "motivation": "do it",
            "acceptance": ["works"], "change_points": ["planner.py"], "priority": "low",
        }]}
        world = FakeWorld([{"category": "review_rejected", "structural_features": ["huge system"], "keywords": []}])
        result = generate_requirements([{"title": "t", "url": "u", "source": "world"}], client, world=world)
        self.assertTrue(len(result) > 0)
        self.assertIn("gate_result", result[0])
        self.assertTrue(result[0]["gate_result"]["passed"])

    @patch("src.molt.planner._circuit_open", return_value=False)
    @patch("src.molt.planner.internal_tasks.filter_items", side_effect=lambda x: x)
    @patch("src.molt.planner.review_gate.check_task", return_value=(True, None))
    @patch("src.molt.planner.validate_draft", return_value=True)
    @patch("src.molt.planner._collect_defined_symbols", return_value=set())
    @patch("src.molt.planner._extract_named_symbols", return_value=[])
    @patch("src.molt.planner._size_over_limit", return_value=False)
    @patch("src.molt.planner._path_rule_reasons", return_value=[])
    @patch("src.molt.planner.build_user_prompt", return_value="prompt")
    @patch("src.molt.planner._inflight_proposed_count", return_value=0)
    @patch("src.molt.planner.internal_tasks.is_internal", return_value=False)
    def test_gate_result_written_on_block(self, *args):
        client = MagicMock()
        client.complete_json.return_value = {"requirements": [{
            "title": "huge system redesign", "node_id": "", "source": "world",
            "source_url": "", "motivation": "huge system rewrite",
            "acceptance": ["works"], "change_points": ["planner.py"], "priority": "low",
        }]}
        world = FakeWorld([{"category": "review_rejected", "structural_features": ["huge system"], "keywords": []}])
        result = generate_requirements([{"title": "t", "url": "u", "source": "world"}], client, world=world)
        # Blocked by pre_gate, so not in final result
        self.assertTrue(len(result) == 0)


if __name__ == "__main__":
    unittest.main()
