import unittest
from unittest.mock import patch
from src.molt import planner


class TestPreGateCheckKnowledge(unittest.TestCase):
    """Verify pre_gate_check integrates failure_knowledge to intercept known patterns."""

    def test_blocked_by_known_keyword(self):
        """A task containing a known review_rejected keyword must return (False, reason)."""
        task = {
            "title": "implement full microservice architecture with distributed tracing",
            "motivation": "build everything at once",
            "acceptance": ["all services deployed"],
            "change_points": ["src/molt/planner.py"],
        }
        with patch.object(planner, "failure_review", create=True) as mock_fr:
            mock_fr.REJECTION_PATTERNS = {
                "review_rejected": {
                    "keywords": ["microservice architecture", "distributed tracing"],
                    "structural_features": [],
                }
            }
            ok, reason = planner.pre_gate_check(task)
        self.assertFalse(ok)
        self.assertIsNotNone(reason)
        self.assertIn("review_rejected", reason)

    def test_blocked_by_structural_feature(self):
        """A task matching structural_features must return (False, reason)."""
        task = {
            "title": "add evaluation framework integration",
            "motivation": "integrate evaluation/ pipeline",
            "acceptance": ["evaluation/ tests pass"],
            "change_points": ["src/molt/planner.py"],
        }
        with patch.object(planner, "failure_review", create=True) as mock_fr:
            mock_fr.REJECTION_PATTERNS = {
                "review_rejected": {
                    "keywords": [],
                    "structural_features": ["evaluation/"],
                }
            }
            ok, reason = planner.pre_gate_check(task)
        self.assertFalse(ok)
        self.assertIn("review_rejected", reason)

    def test_normal_task_passes(self):
        """A task not matching any known pattern returns (True, None)."""
        task = {
            "title": "add input validation to scout", 
            "motivation": "improve robustness",
            "acceptance": ["test passes"],
            "change_points": ["src/molt/scout.py"],
        }
        with patch.object(planner, "failure_review", create=True) as mock_fr:
            mock_fr.REJECTION_PATTERNS = {
                "review_rejected": {
                    "keywords": ["microservice", "distributed"],
                    "structural_features": ["evaluation/"],
                }
            }
            ok, reason = planner.pre_gate_check(task)
        self.assertTrue(ok)
        self.assertIsNone(reason)

    def test_no_patterns_dict_returns_pass(self):
        """When REJECTION_PATTERNS is missing, pass through."""
        task = {"title": "any", "acceptance": ["x"], "change_points": []}
        with patch.object(planner, "failure_review", create=True) as mock_fr:
            mock_fr.REJECTION_PATTERNS = None
            ok, reason = planner.pre_gate_check(task)
        self.assertTrue(ok)
        self.assertIsNone(reason)


if __name__ == "__main__":
    unittest.main()
