"""P2 kernel wiring tests: verdict evidence (W-01), LLM budget (W-04), memory gate/links (W-05)."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from molt import artisan, budget as budget_mod, scout, steward
from molt.config import Settings
from molt.ledger import Ledger
from molt.memory_links import lineage

DIFF_TEXT = "+def answer():\n+    return 42\n"
TEST_OUTPUT = "OK ran 3 tests\n"


def make_settings(tmp: Path, budget_max: int = 60) -> Settings:
    state_dir = tmp / "state"
    (state_dir / "worktrees").mkdir(parents=True, exist_ok=True)
    (tmp / "requirements").mkdir(parents=True, exist_ok=True)
    return Settings(
        repo_root=tmp,
        state_dir=state_dir,
        ledger_path=str(state_dir / "ledger.sqlite"),
        requirements_dir=tmp / "requirements",
        llm_budget_max=budget_max,
    )


def add_requirement(led: Ledger, req_id: str = "REQ-TEST-1") -> dict:
    md = Path(led.path).parent / f"{req_id}.md"
    md.write_text(f"# {req_id}\n", encoding="utf-8")
    led.add_requirement(
        {
            "req_id": req_id,
            "title": "wiring test requirement",
            "source": "manual",
            "source_url": "",
            "priority": "high",
            "status": "proposed",
            "md_path": str(md),
            "motivation": "test",
            "acceptance": ["a1", "a2"],
        }
    )
    return led.rows("SELECT * FROM requirements WHERE req_id = ?", (req_id,))[0]


class _WiringCase(unittest.TestCase):
    """Temporary workspace whose ledger connections are closed before the directory is removed."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="molt-p2-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.settings = make_settings(self.tmp)

    def settings_for(self, budget_max: int = 60) -> Settings:
        self.settings = make_settings(self.tmp, budget_max=budget_max)
        return self.settings

    def open_ledger(self, settings: Settings) -> Ledger:
        led = Ledger(settings.ledger_path)
        self.addCleanup(led.close)
        return led


class VerdictEvidenceWiringTest(_WiringCase):
    """W-01: fabricated quotes force rejection even when the LLM says satisfied=true."""

    def _setup(self):
        settings = self.settings_for()
        led = self.open_ledger(settings)
        req = add_requirement(led)
        task_id = led.add_task(req["id"], "task title", "do the thing", status="done")
        art_dir = settings.state_dir / "artifacts" / f"task-{task_id}"
        art_dir.mkdir(parents=True, exist_ok=True)
        diff = art_dir / "diff.patch"
        diff.write_text(DIFF_TEXT, encoding="utf-8")
        tests = art_dir / "tests.log"
        tests.write_text(TEST_OUTPUT, encoding="utf-8")
        led.add_artifact(task_id, "diff", str(diff), "", "")
        led.add_artifact(task_id, "tests", str(tests), "", "")
        task = dict(led.rows("SELECT * FROM tasks WHERE id = ?", (task_id,))[0])
        return settings, led, req, task

    def _review(self, settings, led, task, verdict):
        worktree = settings.repo_root / "state" / "worktrees" / f"task-{task['id']}"
        worktree.mkdir(parents=True, exist_ok=True)
        task = dict(task, worktree=str(worktree), branch=f"auto/task-{task['id']}")
        checks = {"ok": True, "output": TEST_OUTPUT, "step": "tests"}
        logs: list[str] = []
        with mock.patch.object(steward.sandbox, "run_checks", return_value=checks), mock.patch.object(
            steward.sandbox, "git"
        ) as git_mock, mock.patch.object(steward.sandbox, "git_ok") as git_ok, mock.patch.object(
            steward.sandbox, "snapshot_src"
        ), mock.patch.object(steward.sandbox, "remove_worktree"), mock.patch.object(
            steward.sandbox, "set_activity"
        ), mock.patch.object(
            steward, "review_with_llm", return_value=verdict
        ), mock.patch.object(
            steward, "create_task_for_requirement"
        ) as create_task:
            git_mock.return_value = SimpleNamespace(stdout=DIFF_TEXT)
            git_ok.return_value = "abc1234"
            outcome = steward.review_task(settings, settings.repo_root, led, task, client=None, log=logs.append)
        return outcome, logs, create_task

    def test_fabricated_quote_is_rejected(self):
        settings, led, _req, task = self._setup()
        verdict = {
            "satisfied": True,
            "summary": "looks good",
            "items": [{"id": "E1", "artifact": "tests.log", "quote": "tests passed: 999"}],
        }
        outcome, logs, create_task = self._review(settings, led, task, verdict)
        self.assertEqual(outcome["status"], "rejected")
        self.assertIn("E1", outcome["reason"])
        self.assertIn("证据", outcome["reason"])
        self.assertTrue(any("unverified=['E1']" in line for line in logs))
        stored = led.rows("SELECT status FROM tasks WHERE id = ?", (task["id"],))[0]
        self.assertEqual(stored["status"], "rejected")
        create_task.assert_called_once()

    def test_verbatim_quote_merges(self):
        settings, led, _req, task = self._setup()
        verdict = {
            "satisfied": True,
            "summary": "satisfied",
            "items": [{"id": "E1", "artifact": "tests.log", "quote": "OK ran 3 tests"}],
        }
        outcome, _logs, _create_task = self._review(settings, led, task, verdict)
        self.assertEqual(outcome["status"], "merged")
        self.assertTrue(led.get_meta("pending_version"))

    def test_quote_against_missing_artifact_is_rejected(self):
        settings, led, _req, task = self._setup()
        verdict = {
            "satisfied": True,
            "summary": "satisfied",
            "items": [{"id": "E7", "artifact": "unknown.log", "quote": "anything"}],
        }
        outcome, _logs, _create_task = self._review(settings, led, task, verdict)
        self.assertEqual(outcome["status"], "rejected")
        self.assertIn("E7", outcome["reason"])

    def test_review_with_llm_parses_items(self):
        client = SimpleNamespace(
            complete_json=mock.Mock(
                return_value={
                    "satisfied": True,
                    "summary": "ok",
                    "items": [
                        {"id": "E1", "artifact": "tests.log", "quote": "OK ran 3 tests"},
                        {"id": "", "artifact": "diff.patch", "quote": "+def answer():"},
                        {"artifact": "tests.log", "quote": ""},
                        "not-a-dict",
                    ],
                }
            )
        )
        requirement = {"req_id": "REQ-1", "title": "t", "acceptance": ["a"]}
        task = {"instructions": "i"}
        verdict = steward.review_with_llm(client, requirement, task, DIFF_TEXT, TEST_OUTPUT, lambda _m: None)
        self.assertTrue(verdict["satisfied"])
        self.assertEqual([item["id"] for item in verdict["items"]], ["E1", "E2"])
        self.assertEqual(verdict["items"][1]["quote"], "+def answer():")


def _exhaust(settings, cap: int = 1) -> None:
    """Spend the whole daily cap so the next consume hits the limit (0 now means unlimited)."""
    b = budget_mod.daily_budget(settings.state_dir, cap)
    for _ in range(cap):
        b.consume()


class BudgetWiringTest(_WiringCase):
    """W-04: scout and artisan consume the shared daily LLM budget."""

    def test_scout_budget_exhausted_skips_llm_and_writes_event(self):
        settings = self.settings_for(budget_max=1)
        _exhaust(settings, 1)
        led = self.open_ledger(settings)
        client = SimpleNamespace(
            complete_json=mock.Mock(side_effect=AssertionError("LLM must not be called")),
            snapshot=lambda: {},
        )
        items = [
            {"external_id": "ext-1", "source": "github", "url": "http://example.test/x", "title": "t", "summary": "s"}
        ]
        summary = scout.run_cycle(settings, ledger=led, client=client, collect=lambda _s, _log: list(items))
        client.complete_json.assert_not_called()
        self.assertEqual(summary["errors"], [])
        actions = [row["action"] for row in led.rows("SELECT action FROM events ORDER BY id")]
        self.assertIn("budget_exhausted", actions)
        self.assertEqual(led.list_requirements(limit=10), [])
        blocked = led.rows("SELECT COUNT(*) AS n FROM requirements WHERE status = 'blocked'")[0]["n"]
        self.assertEqual(blocked, 0)

    def test_scout_budget_spent_after_first_call(self):
        settings = self.settings_for(budget_max=1)
        led = self.open_ledger(settings)
        client = SimpleNamespace(
            complete_json=mock.Mock(return_value={"requirements": []}),
            snapshot=lambda: {},
        )
        first_items = [
            {"external_id": "ext-1", "source": "github", "url": "http://example.test/a", "title": "t", "summary": "s"}
        ]
        second_items = [
            {"external_id": "ext-2", "source": "github", "url": "http://example.test/b", "title": "t2", "summary": "s2"}
        ]
        scout.run_cycle(settings, ledger=led, client=client, collect=lambda _s, _log: list(first_items))
        self.assertEqual(client.complete_json.call_count, 1)
        client.complete_json.side_effect = AssertionError("budget already spent")
        scout.run_cycle(settings, ledger=led, client=client, collect=lambda _s, _log: list(second_items))
        self.assertEqual(client.complete_json.call_count, 1)
        actions = [row["action"] for row in led.rows("SELECT action FROM events ORDER BY id")]
        self.assertIn("budget_exhausted", actions)
        blocked = led.rows("SELECT COUNT(*) AS n FROM requirements WHERE status = 'blocked'")[0]["n"]
        self.assertEqual(blocked, 0)

    def test_artisan_budget_exhausted_requeues_without_attempt_penalty(self):
        settings = self.settings_for(budget_max=1)
        _exhaust(settings, 1)
        led = self.open_ledger(settings)
        req = add_requirement(led)
        task_id = led.add_task(req["id"], "task title", "instructions")
        task = led.claim_next_queued_task("artisan-test", lease_seconds=900)
        assert task is not None
        self.assertEqual(task["attempts"], 1)
        client = SimpleNamespace(complete_json=mock.Mock(side_effect=AssertionError("LLM must not be called")))
        with mock.patch.object(artisan.sandbox, "current_branch", return_value="feat/self-evolution"), \
            mock.patch.object(artisan.sandbox, "create_worktree") as create_worktree, \
            mock.patch.object(artisan.sandbox, "remove_worktree") as remove_worktree, \
            mock.patch.object(artisan.sandbox, "set_activity"):
            create_worktree.side_effect = (
                lambda _repo, _branch, worktree, _base: Path(worktree).mkdir(parents=True, exist_ok=True)
            )
            result = artisan.process_task(settings, settings.repo_root, led, task, client, lambda _m: None)
        self.assertEqual(result["status"], "budget_exhausted")
        client.complete_json.assert_not_called()
        remove_worktree.assert_called_once()
        stored = led.rows(
            "SELECT status, attempts, assignee, worktree, branch FROM tasks WHERE id = ?", (task_id,)
        )[0]
        self.assertEqual(stored["status"], "queued")
        self.assertEqual(stored["attempts"], 0)
        self.assertEqual(stored["assignee"], "")
        self.assertEqual(stored["worktree"], "")
        self.assertEqual(stored["branch"], "")
        actions = [row["action"] for row in led.rows("SELECT action FROM events ORDER BY id")]
        self.assertIn("budget_exhausted", actions)


class MemoryWiringTest(_WiringCase):
    """W-05: memory gate, version revalidation, caps, test-code stripping and lineage edges."""

    def test_prepare_knowledge_filters_caps_and_strips(self):
        records = [
            {"id": 1, "kind": "recovery_case", "content": "quarantined case", "reuse_success_count": 0},
            {"id": 2, "kind": "recovery_case", "content": "reusable case", "reuse_success_count": 1},
            {"id": 3, "kind": "lesson", "content": "stale lesson", "version": "v0", "revalidated": False},
            {
                "id": 4,
                "kind": "lesson",
                "content": "Lesson:\n```python\ndef test_secret():\n    assert False\n```\nkeep this line",
            },
        ]
        fake_ledger = SimpleNamespace(recent_knowledge=lambda limit=8: list(records))
        entries = artisan.prepare_knowledge(fake_ledger, active_version="v1")  # type: ignore[arg-type]
        texts = [entry["text"] for entry in entries]
        joined = "\n".join(texts)
        self.assertNotIn("quarantined case", joined)
        self.assertNotIn("stale lesson", joined)
        self.assertIn("reusable case", joined)
        self.assertIn("Lesson:", joined)
        self.assertIn("keep this line", joined)
        self.assertNotIn("def test_secret", joined)
        self.assertNotIn("assert False", joined)
        self.assertEqual([entry["id"] for entry in entries], [2, 4])

    def test_prepare_knowledge_enforces_count_and_char_caps(self):
        long_text = "x" * 1000
        records = [{"id": index, "kind": "lesson", "content": f"{index}-" + long_text} for index in range(10)]
        fake_ledger = SimpleNamespace(recent_knowledge=lambda limit=8: list(records))
        entries = artisan.prepare_knowledge(fake_ledger, active_version="")  # type: ignore[arg-type]
        self.assertLessEqual(len(entries), artisan.KNOWLEDGE_MAX_ITEMS)
        for entry in entries:
            self.assertLessEqual(len(entry["text"]), artisan.KNOWLEDGE_MAX_CHARS)
        self.assertLessEqual(sum(len(entry["text"]) for entry in entries), artisan.KNOWLEDGE_TOTAL_CHARS)

    def test_add_knowledge_records_derived_from_links(self):
        settings = self.settings_for()
        led = self.open_ledger(settings)
        kid = led.add_knowledge("lesson body", kind="lesson", refs="REQ-TEST-1, REQ-TEST-2")
        edges = lineage(led.conn, f"knowledge:{kid}")
        self.assertEqual({edge["dst_id"] for edge in edges}, {"REQ-TEST-1", "REQ-TEST-2"})
        self.assertTrue(all(edge["relation"] == "derived_from" for edge in edges))

    def test_artisan_prompt_uses_gated_knowledge_and_records_links(self):
        settings = self.settings_for()
        led = self.open_ledger(settings)
        req = add_requirement(led)
        task_id = led.add_task(req["id"], "task title", "instructions")
        quarantined_id = led.add_knowledge("do not inject me", kind="recovery_case")
        lesson_id = led.add_knowledge("useful lesson for artisan", kind="lesson")
        task = led.claim_next_queued_task("artisan-test", lease_seconds=900)
        assert task is not None
        captured: list[list[str]] = []

        def fake_user(_repo, _worktree, _requirement, _task, knowledge, _failure):
            captured.append(list(knowledge))
            return "PROMPT"

        client = SimpleNamespace(complete_json=mock.Mock(side_effect=RuntimeError("llm down")))
        with mock.patch.object(artisan, "build_artisan_user", side_effect=fake_user), \
            mock.patch.object(artisan.sandbox, "current_branch", return_value="feat/self-evolution"), \
            mock.patch.object(artisan.sandbox, "create_worktree") as create_worktree, \
            mock.patch.object(artisan.sandbox, "remove_worktree"), \
            mock.patch.object(artisan.sandbox, "set_activity"):
            create_worktree.side_effect = (
                lambda _repo, _branch, worktree, _base: Path(worktree).mkdir(parents=True, exist_ok=True)
            )
            result = artisan.process_task(settings, settings.repo_root, led, task, client, lambda _m: None)
        self.assertEqual(result["status"], "failed")
        self.assertTrue(captured)
        first_prompt_knowledge = "\n".join(captured[0])
        self.assertIn("useful lesson for artisan", first_prompt_knowledge)
        self.assertNotIn("do not inject me", first_prompt_knowledge)
        lesson_edges = lineage(led.conn, f"knowledge:{lesson_id}")
        self.assertTrue(
            any(
                edge["src_id"] == f"task:{task_id}" and edge["relation"] == "used_knowledge"
                for edge in lesson_edges
            )
        )
        quarantine_edges = lineage(led.conn, f"knowledge:{quarantined_id}")
        self.assertFalse(any(edge["relation"] == "used_knowledge" for edge in quarantine_edges))


if __name__ == "__main__":
    unittest.main()
