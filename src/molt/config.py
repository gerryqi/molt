"""Project settings loaded from the environment and the project .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from . import workspace

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _find_repo_root() -> Path:
    """Locate the workspace root even when running from a version snapshot under state/versions/."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / ".git").exists() or (parent / ".env").exists():
            return parent
    return here.parents[2]


PROJECT_ROOT = _find_repo_root()


def _read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def env_map() -> dict[str, str]:
    merged: dict[str, str] = {}
    env_file = PROJECT_ROOT / ".env"
    merged.update(_read_env(env_file))
    merged.update({k: v for k, v in os.environ.items() if k.startswith(("MOLT_", "GITHUB_"))})
    return merged


DEFAULT_ARXIV_QUERIES = (
    'all:"self-evolving"',
    'all:"self-improving" AND all:"agent"',
    'all:"self-modifying" AND all:"code"',
    'all:"automated program repair" AND all:"LLM"',
    'all:"prompt optimization"',
)

DEFAULT_GITHUB_WATCHLIST = (
    "SWE-agent/SWE-agent",
    "Aider-AI/aider",
    "stanfordnlp/dspy",
    "letta-ai/letta",
)


@dataclass
class Settings:
    llm_base_url: str = "https://api.deepseek.com"
    llm_model: str = "deepseek-flash"
    llm_api_key: str = ""
    github_token: str = ""
    arxiv_queries: tuple[str, ...] = field(default_factory=lambda: DEFAULT_ARXIV_QUERIES)
    github_watchlist: tuple[str, ...] = field(default_factory=lambda: DEFAULT_GITHUB_WATCHLIST)
    interval_seconds: int = 7200
    llm_budget_max: int = 120
    repo_root: Path = field(default_factory=lambda: PROJECT_ROOT)
    requirements_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "requirements")
    state_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "state")
    ledger_path: str = field(default_factory=lambda: str(PROJECT_ROOT / "state" / "ledger.sqlite"))

    @classmethod
    def load(cls) -> "Settings":
        env = env_map()
        watchlist = tuple(
            repo.strip()
            for repo in env.get("MOLT_GITHUB_WATCHLIST", "").split(",")
            if repo.strip()
        ) or DEFAULT_GITHUB_WATCHLIST
        prof = workspace.current()
        root = Path(prof.root) if prof.root else PROJECT_ROOT
        control_state = PROJECT_ROOT / "state"
        if prof.mode != "self":
            # nova instances: repo/requirements live in the instance; ledger, budgets,
            # worktrees and logs stay on the shared Molt control plane.
            prof_watch = tuple(prof.github_watchlist) or watchlist
            prof_queries = tuple(prof.arxiv_queries) or DEFAULT_ARXIV_QUERIES
            return cls(
                llm_base_url=(env.get("MOLT_LLM_BASE_URL") or "https://api.deepseek.com").rstrip("/"),
                llm_model=env.get("MOLT_LLM_MODEL", "deepseek-flash"),
                llm_api_key=env.get("MOLT_LLM_API_KEY", ""),
                github_token=env.get("GITHUB_TOKEN", ""),
                github_watchlist=prof_watch,
                arxiv_queries=prof_queries,
                llm_budget_max=int(env.get("MOLT_LLM_BUDGET_MAX") or 120),
                interval_seconds=int(
                    env.get("MOLT_SCOUT_INTERVAL_SECONDS") or env.get("MOLT_INTERVAL_SECONDS") or 7200
                ),
                repo_root=root,
                requirements_dir=root / "requirements",
                state_dir=control_state,
                ledger_path=str(control_state / "ledger.sqlite"),
            )
        return cls(
            llm_base_url=(env.get("MOLT_LLM_BASE_URL") or "https://api.deepseek.com").rstrip("/"),
            llm_model=env.get("MOLT_LLM_MODEL", "deepseek-flash"),
            llm_api_key=env.get("MOLT_LLM_API_KEY", ""),
            github_token=env.get("GITHUB_TOKEN", ""),
            github_watchlist=watchlist,
            llm_budget_max=int(env.get("MOLT_LLM_BUDGET_MAX") or 120),
            interval_seconds=int(
                env.get("MOLT_SCOUT_INTERVAL_SECONDS") or env.get("MOLT_INTERVAL_SECONDS") or 7200
            ),
        )
