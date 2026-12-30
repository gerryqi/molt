"""B-07 budget semantics: LLM cap/restart/resume, artisan requeue, source budget view."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from molt import artisan, planner, scout
from molt.budget import LlmBudget, SourceBudget, daily_budget, source_budget
from molt.config import Settings
from molt.ledger import Ledger
from molt.summary import collect_summary


class FakePlannerClient:
    def __init__(self):
        self.calls = 0

    def complete_json(self, system, user, **kwargs):
        self.calls += 1
        return {"requirements": []}

    def snapshot(self):
        return {"calls": self.calls}


class _FakeLedger:
    def __init__(self):
        self.audits = []

    def audit(self, *args):
        self.audits.append(args)


class _NoLLMClient:
    def complete_json(self, *args, **kwargs):
        raise AssertionError("LLM must not be called when the budget is exhausted")

    def snapshot(self):
        return {}


class BudgetSemanticsTest(unittest.TestCase):
    def test_budget_of_one_and_snapshot_end_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            budget = LlmBudget(max_calls=1, state_dir=Path(tmp))
            self.assertTrue(budget.consume())
            self.assertFalse(budget.consume())
            self.assertTrue(budget.exhausted)
            snapshot = budget.snapshot()
            self.assertEqual(snapshot["calls"], 1)
            self.assertEqual(snapshot["max_calls"], 1)
            self.assertEqual(snapshot["remaining"], 0)
            self.assertTrue(snapshot["exhausted"])
            self.assertEqual(snapshot["end_reason"], "exhausted")

    def test_restart_restores_spent_calls_and_reserve(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            name = "llm_budget_20261224.json"
            first = LlmBudget(max_calls=3, state_dir=state, name=name)
            self.assertTrue(first.reserve(2))
            second = LlmBudget(max_calls=3, state_dir=state, name=name)
            self.assertEqual(second.calls, 2)
            self.assertEqual(second.remaining(), 1)
            self.assertTrue(second.consume())
            self.assertFalse(second.consume())
            self.assertEqual(second.end_reason, "exhausted")
            stored = json.loads((state / name).read_text(encoding="utf-8"))
            self.assertEqual(stored["calls"], 3)
            self.assertEqual(stored["end_reason"], "exhausted")

    def test_daily_budget_file_is_per_day(self):
        self.assertEqual(daily_budget_file_name(0), "llm_budget_19700101.json")

    def test_planner_budget_one_distinguishes_budget_from_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            budget = LlmBudget(max_calls=1, state_dir=Path(tmp))
            client = FakePlannerClient()
            ledger = _FakeLedger()
            items = [{"url": "https://example/x", "source": "arxiv", "title": "t", "summary": "s"}]
            planner.generate_requirements(items, client, budget=budget, ledger=ledger)
            self.assertEqual(client.calls, 1)
            result = planner.generate_requirements(items, client, budget=budget, ledger=ledger)
            self.assertEqual(result, [])
            self.assertEqual(client.calls, 1)
            audits = [args for args in ledger.audits if args[1] == "budget_exhausted"]
            self.assertEqual(len(audits), 1)
            details = audits[0][3]
            self.assertEqual(details["failure_class"], "budget_exhausted")
            self.assertEqual(details["end_reason"], "exhausted")

    def test_source_budget_limits_429_cooldown_and_view(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            sb = SourceBudget(state, limits={"arxiv": 2, "github": 5})
            self.assertTrue(sb.consume("arxiv", now=1000.0))
            self.assertTrue(sb.consume("arxiv", now=1000.0))
            self.assertFalse(sb.consume("arxiv", now=1000.0))
            gate = sb.check("arxiv", now=1000.0)
            self.assertFalse(gate["allowed"])
            self.assertEqual(gate["reason"], "budget")
            sb.note_429("github", 60, now=1000.0)
            gate429 = sb.check("github", now=1010.0)
            self.assertFalse(gate429["allowed"])
            self.assertEqual(gate429["reason"], "cooldown")
            self.assertEqual(gate429["cooldown_remaining"], 50)
            # restart restores the persisted 429 cooldown and call counts
            again = SourceBudget(state, limits={"arxiv": 2, "github": 5}, name=sb.state_path.name)
            view = again.view(now=1010.0)
            self.assertTrue(view["any_cooldown"])
            self.assertTrue(view["sources"]["arxiv"]["exhausted"])
            self.assertEqual(view["sources"]["github"]["cooldown_remaining"], 50)
            self.assertFalse(again.check("github", now=1059.0)["allowed"])
            self.assertTrue(again.check("github", now=1061.0)["allowed"])
            self.assertTrue(again.consume("github", now=1100.0))

    def test_scout_llm_calls_are_counted_in_cycle_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            root = Path(__file__).resolve().parents[1]
            settings = SimpleNamespace(
                ledger_path=str(tmp_path / "ledger.sqlite"),
                repo_root=str(root),
                state_dir=tmp_path / "state",
                requirements_dir=tmp_path / "requirements",
                interval_seconds=60,
                llm_budget_max=1,
                github_watchlist=[],
                arxiv_queries=(),
                github_token="",
            )
            led = Ledger(settings.ledger_path)
            try:
                client = FakePlannerClient()
                with mock.patch.object(scout.seed, "load_seed", return_value={"mode": "test"}), mock.patch.object(
                    scout.seed, "ensure_seed_version", return_value=1
                ), mock.patch.object(scout.features, "sync", return_value=[]), mock.patch.object(
                    scout.features, "tree_text", return_value=""
                ), mock.patch.object(scout.sandbox, "set_activity"):
                    first_item = {
                        "external_id": "test:budget-1",
                        "source": "arxiv",
                        "title": "self evolution technique",
                        "url": "https://example.invalid/1",
                        "summary": "normal summary",
                        "published": "2026-01-01",
                    }
                    first = scout.run_cycle(settings, ledger=led, client=client, collect=lambda s, log: [dict(first_item)])
                    second_item = dict(first_item, external_id="test:budget-2", url="https://example.invalid/2")
                    second = scout.run_cycle(settings, ledger=led, client=client, collect=lambda s, log: [dict(second_item)])
                self.assertTrue(first["llm_called"])
                self.assertEqual(first["budget"]["calls"], 1)
                self.assertFalse(second["llm_called"])
                self.assertEqual(second["budget"]["calls"], 1)
                self.assertTrue(second["budget"]["exhausted"])
                cycles = [
                    json.loads(row["details_json"])
                    for row in led.rows("SELECT action, details_json FROM events WHERE action = 'cycle_done' ORDER BY id")
                ]
                self.assertEqual(cycles[0]["budget"]["calls"], 1)
                self.assertEqual(cycles[1]["budget"]["end_reason"], "exhausted")
                self.assertEqual(cycles[1]["llm_called"], False)
            finally:
                led.close()


def daily_budget_file_name(now: float) -> str:
    from molt.budget import daily_budget_file

    return daily_budget_file(now)


def _git(cwd: Path, *args: str) -> None:
    res = subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60
    )
    if res.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {res.stderr or res.stdout}")


class ArtisanBudgetRequeueTest(unittest.TestCase):
    def test_budget_exhausted_requeues_without_counting_attempt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            (root / "src" / "molt").mkdir(parents=True)
            (root / "src" / "molt" / "__init__.py").write_text('"""t."""\n', encoding="utf-8")
            (root / "tests").mkdir()
            (root / "tests" / "test_base.py").write_text(
                "import unittest\n\nclass BaseTest(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n",
                encoding="utf-8",
            )
            _git(root, "init", "-q")
            _git(root, "config", "user.email", "budget@example.test")
            _git(root, "config", "user.name", "Budget Test")
            _git(root, "checkout", "-q", "-b", "feat/budget")
            _git(root, "add", "-A")
            _git(root, "commit", "-q", "-m", "base")
            state = root / "state"
            (state / "worktrees").mkdir(parents=True)
            settings = Settings(
                repo_root=root,
                state_dir=state,
                ledger_path=str(state / "ledger.sqlite"),
                requirements_dir=root / "requirements",
                llm_budget_max=1,
                llm_api_key="test",
            )
            from molt.budget import daily_budget as _daily

            _daily(state, 1).consume(1)
            settings.requirements_dir.mkdir(parents=True, exist_ok=True)
            led = Ledger(settings.ledger_path)
            try:
                led.add_requirement(
                    {
                        "req_id": "REQ-BUDGET-1",
                        "title": "budget requeue",
                        "source": "manual",
                        "status": "building",
                        "motivation": "m",
                        "acceptance": ["a1", "a2"],
                        "change_points": ["src/molt/artisan.py"],
                    }
                )
                req = led.rows("SELECT * FROM requirements WHERE req_id = 'REQ-BUDGET-1'")[0]
                task_id = led.add_task(req["id"], "budget task", "do work", status="leased")
                task = dict(led.rows("SELECT * FROM tasks WHERE id = ?", (task_id,))[0])
                outcome = artisan.process_task(settings, root, led, task, _NoLLMClient(), lambda _m: None)
                self.assertEqual(outcome["status"], "budget_exhausted")
                row = led.rows("SELECT * FROM tasks WHERE id = ?", (task_id,))[0]
                self.assertEqual(row["status"], "queued")
                self.assertEqual(int(row["attempts"]), 0)
                self.assertIn("budget_exhausted", row["result_summary"])
                audits = led.rows("SELECT action, details_json FROM events WHERE action = 'budget_exhausted'")
                self.assertEqual(len(audits), 1)
                details = json.loads(audits[0]["details_json"])
                self.assertEqual(details["failure_class"], "budget_exhausted")
                self.assertEqual(details["end_reason"], "exhausted")
                self.assertEqual(details["budget"]["calls"], 1)  # the single allowed call was already spent
                self.assertTrue(led.verify_audit())
            finally:
                led.close()


class SummaryBudgetTest(unittest.TestCase):
    def test_summary_exposes_llm_and_source_budget_and_failure_classes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "state").mkdir()
            settings = Settings(
                repo_root=root,
                state_dir=root / "state",
                ledger_path=str(root / "state" / "ledger.sqlite"),
                llm_budget_max=5,
            )
            led = Ledger(settings.ledger_path)
            try:
                led.conn.execute(
                    "INSERT INTO requirements(req_id, title, status, created_at, updated_at) VALUES('REQ-B', 'b', 'deployed', '2026-12-24', '2026-12-24')"
                )
                led.conn.execute(
                    "INSERT INTO tasks(requirement_id, title, status, failure_class, created_at, updated_at)"
                    " VALUES(1, 't', 'failed', 'budget_exhausted', '2026-12-24', '2026-12-24')"
                )
                led.conn.commit()
            finally:
                led.close()
            budget = daily_budget(settings.state_dir, 5)
            budget.consume()
            source_budget(settings.state_dir).consume("arxiv")
            payload = collect_summary(settings)
            self.assertEqual(payload["budget"]["llm"]["calls"], 1)
            self.assertEqual(payload["budget"]["llm"]["max_calls"], 5)
            self.assertEqual(payload["budget"]["llm"]["remaining"], 4)
            self.assertEqual(payload["budget"]["failure_classes"], {"budget_exhausted": 1})
            self.assertEqual(payload["budget"]["sources"]["sources"]["arxiv"]["calls"], 1)
            self.assertIn("github", payload["budget"]["sources"]["sources"])


if __name__ == "__main__":
    unittest.main()
