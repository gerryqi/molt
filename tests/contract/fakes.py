"""Shared fakes/helpers for tests/contract (no network, no real LLM, temp git repos)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from molt.config import Settings


class FakeLLMClient:
    """Queue-driven fake LLM: each complete_json call pops the next scripted reply.

    A reply can be a dict (returned as-is), a callable(system, user) -> dict, or an
    Exception instance (raised to simulate an invalid/truncated model response).
    """

    def __init__(self, replies: list[Any]):
        self.replies = list(replies)
        self.calls: list[dict[str, Any]] = []

    def complete_json(self, system: str, user: str, **kwargs: Any) -> dict[str, Any]:
        self.calls.append({"system": system, "user": user, "kwargs": kwargs})
        if not self.replies:
            raise AssertionError("FakeLLMClient ran out of scripted replies")
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        if callable(reply):
            return reply(system, user)
        return reply

    def snapshot(self) -> dict[str, int]:
        return {"calls": len(self.calls), "total_tokens": 0}


def git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    if res.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {res.stderr or res.stdout}")
    return res.stdout.strip()


def init_temp_repo(root: Path, branch: str = "feat/contract") -> Path:
    """Create a tiny git repo with a passing base test and the package layout Molt expects."""
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q")
    git(root, "config", "user.email", "contract@example.test")
    git(root, "config", "user.name", "Molt Contract")
    git(root, "checkout", "-q", "-b", branch)
    (root / "src" / "molt").mkdir(parents=True, exist_ok=True)
    (root / "src" / "molt" / "__init__.py").write_text(
        '"""Contract temp repo package."""\n', encoding="utf-8"
    )
    (root / "tests").mkdir(parents=True, exist_ok=True)
    (root / "tests" / "test_contract_base.py").write_text(
        "import unittest\n\n\n"
        "class BaseTest(unittest.TestCase):\n"
        "    def test_repo_is_ready(self):\n"
        "        self.assertTrue(True)\n",
        encoding="utf-8",
    )
    (root / "tests" / "auto").mkdir(parents=True, exist_ok=True)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base: contract temp repo")
    return root


def make_settings(root: Path, budget_max: int = 60) -> Settings:
    state_dir = root / "state"
    (state_dir / "worktrees").mkdir(parents=True, exist_ok=True)
    (root / "requirements").mkdir(parents=True, exist_ok=True)
    return Settings(
        repo_root=root,
        state_dir=state_dir,
        ledger_path=str(state_dir / "ledger.sqlite"),
        requirements_dir=root / "requirements",
        llm_budget_max=budget_max,
        llm_api_key="test",
    )
