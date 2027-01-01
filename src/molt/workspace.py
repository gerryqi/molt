"""Workspace profiles: turn "who is the host" from hard-coded paths into data.

Part of the nova/incubation plan (docs: .hermes/plans/2026-12-29_nova-incubation-mode.md, P1).
The self-evolution pipeline (scout -> planner -> steward -> artisan -> anchor) is a
specialisation of a generic evolution instance whose identity is: root dir, package
name, sandbox policy (frozen/editable/new-file), evaluator steps, world-topic prompt
and deploy semantics. SELF_PROFILE reproduces today's Molt behaviour byte-for-byte;
nova profiles (P2) are registered in `state/workspaces.json` and selected once per
process via the MOLT_WORKSPACE env var (process model B: one process = one workspace,
so module-level constant derivation at import time is correct).

This module is a leaf: no imports from other molt modules beyond stdlib.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_WORKSPACE_ID = "self"
WORKSPACE_ENV = "MOLT_WORKSPACE"
REGISTRY_NAME = "workspaces.json"

# --- Molt self profile literals (historically hard-coded across modules) ------
SELF_FROZEN: tuple[str, ...] = (
    "src/molt/ledger.py",
    "src/molt/steward.py",
    "src/molt/artisan.py",
    "src/molt/anchor.py",
    "src/molt/config.py",
    "src/molt/llm.py",
    "src/molt/sandbox.py",
    "src/molt/proof_gate.py",
    "src/molt/reviewers.py",
    "src/molt/repeat_failures.py",
    "src/molt/web_gate.py",
    # console build/config + auth UI + dictionary loader stay developer-owned (F-023)
    "web/package.json",
    "web/package-lock.json",
    "web/next.config.mjs",
    "web/next-env.d.ts",
    "web/tsconfig.json",
    "web/postcss.config.mjs",
    "web/eslint.config.mjs",
    "web/vitest.config.ts",
    "web/vitest.setup.ts",
    "web/playwright.config.ts",
    "web/src/i18n/index.tsx",
    "web/src/components/LoginView.tsx",
    "web/src/lib/AuthContext.tsx",
)
SELF_EDITABLE: tuple[str, ...] = (
    "src/molt/scout.py",
    "src/molt/planner.py",
    "src/molt/world.py",
    "src/molt/__main__.py",
)
SELF_EDITABLE_PREFIXES: tuple[str, ...] = (
    "web/src/components/",
    "web/src/lib/",
    "web/src/app/",
    "web/src/i18n/",
)
SELF_READONLY_PATTERNS: tuple[str, ...] = (
    r"\.test\.[jt]sx?$",
    r"\.spec\.[jt]sx?$",
)
SELF_PROTECTED_PREFIXES: tuple[str, ...] = (
    "tests/",
    "requirements/",
    "state/",
    "web/e2e/",
    "web/src/test/",
    "web/src/app/login/",
    "web/src/app/users/",
    "web/src/app/menus/",
)
SELF_NEW_FILE_PATTERNS: tuple[str, ...] = (
    r"^src/molt/[a-z_][a-z0-9_]*\.py$",
    r"^tests/auto/test_[a-z0-9_]+\.py$",
    r"^web/src/components/[A-Z][A-Za-z0-9]*\.tsx$",
    r"^web/src/components/[A-Z][A-Za-z0-9]*\.test\.tsx$",
    r"^web/src/lib/[a-z_][a-z0-9_]*\.ts$",
    r"^web/src/app/[a-z0-9][a-z0-9/_-]*\.tsx$",
)
SELF_GLOBS: tuple[str, ...] = (
    "src/molt/*.py",
    "tests/auto/test_*.py",
    "web/src/components/*.tsx",
    "web/src/lib/*.ts",
    "web/src/app/**/*.tsx",
)
SELF_TOPIC_RULES = (
    "请从本轮抓取到的 GitHub/arXiv 条目中，只挑选与「自我迭代系统」直接相关的点，写成可执行、可验收的需求卡：\n"
    "自我进化/自我改进 agent、提示词自动优化、自我调试与自动改代码、自我评测基准、记忆与经验回放、"
    "自修改的安全/回滚/沙箱、需求→代码自动化。与本主题无关的条目一律忽略。\n"
)
SELF_IDENTITY = (
    "你是 Molt 的世界监控器。Molt 是一个自我迭代系统：监控世界 → 把灵感变成需求 → 让 LLM 修改自己的代码 → "
    "用测试与基准验证 → 自动部署或回滚。\n"
)
SELF_ARTISAN_IDENTITY = (
    "你是 Molt 的 Artisan（执行工匠）。你根据需求卡和验收标准，修改 Molt 自己的源码，并写好自动化测试。\n"
)


@dataclass(frozen=True)
class WorkspaceProfile:
    id: str = DEFAULT_WORKSPACE_ID
    mode: str = "self"                       # self | nova
    pkg: str = "molt"
    root: str = ""                           # "" => host repo (self)
    status: str = "active"
    deploy: str = "anchor"                   # anchor | scaffold | none
    # sandbox policy
    frozen: tuple[str, ...] = SELF_FROZEN
    editable: tuple[str, ...] = SELF_EDITABLE
    editable_prefixes: tuple[str, ...] = ()
    readonly_patterns: tuple[str, ...] = ()
    new_file_patterns: tuple[str, ...] = SELF_NEW_FILE_PATTERNS
    new_file_globs: tuple[str, ...] = SELF_GLOBS
    tests_dir: str = "tests"
    auto_tests_dir: str = "tests/auto"
    # _check_path: paths under these prefixes are frozen unless they start with auto_exception
    protected_prefixes: tuple[str, ...] = SELF_PROTECTED_PREFIXES
    auto_exception: str = "tests/auto/"
    # world sources (nova override; empty => fall back to shared defaults)
    github_watchlist: tuple[str, ...] = ()
    arxiv_queries: tuple[str, ...] = ()
    # prompts
    identity: str = SELF_IDENTITY
    topic_rules: str = SELF_TOPIC_RULES
    artisan_identity: str = SELF_ARTISAN_IDENTITY
    project_name: str = "Molt"

    @property
    def src_dir(self) -> str:
        return f"src/{self.pkg}"

    @property
    def diff_prefixes(self) -> tuple[str, ...]:
        return (f"{self.src_dir}/", f"{self.auto_tests_dir}/", "web/src/")

    def compiled_new_file(self) -> tuple[re.Pattern[str], ...]:
        return tuple(re.compile(p) for p in self.new_file_patterns)

    def compiled_readonly(self) -> tuple[re.Pattern[str], ...]:
        return tuple(re.compile(p) for p in self.readonly_patterns)

    def new_file_rule(self) -> str:
        return " 或 ".join(self.new_file_globs)

    def path_rule_text(self) -> str:
        parts = list(self.editable) + [f"{prefix}*" for prefix in self.editable_prefixes]
        if parts:
            editable_text = "、".join(parts)
        else:
            editable_text = f"{self.src_dir}/*.py 与 {self.auto_tests_dir}/test_*.py 中的现有文件"
        return (
            "可写路径白名单：只能修改 "
            + editable_text
            + "；只能新建 "
            + self.new_file_rule()
            + "；"
            "其他路径（如 evaluation/、docs/、scripts/、configs/、web 配置与登录/测试目录 等）不允许写入，需求、工单与测试也不得依赖这些路径。"
        )


SELF_PROFILE = WorkspaceProfile(
    editable_prefixes=SELF_EDITABLE_PREFIXES,
    readonly_patterns=SELF_READONLY_PATTERNS,
)

_CACHE: dict[str, WorkspaceProfile] = {DEFAULT_WORKSPACE_ID: SELF_PROFILE}


def _field_defaults() -> dict[str, Any]:
    from dataclasses import fields

    return {f.name: getattr(SELF_PROFILE, f.name) for f in fields(SELF_PROFILE)}


def _build(raw: dict[str, Any]) -> WorkspaceProfile:
    """Build a profile from registry dict; derive package-related defaults for nova."""
    data = dict(raw)
    pkg = str(data.get("pkg") or "app")
    # nova defaults: derive sandbox policy from pkg unless the registry overrides them
    if "new_file_patterns" not in data:
        data["new_file_patterns"] = (
            rf"^src/{re.escape(pkg)}/[a-z_][a-z0-9_]*\.py$",
            r"^tests/test_[a-z0-9_]+\.py$",
        )
    if "new_file_globs" not in data:
        data["new_file_globs"] = (f"src/{pkg}/*.py", "tests/test_*.py")
    if "frozen" not in data:
        data["frozen"] = ()
    if "protected_prefixes" not in data:
        data["protected_prefixes"] = ("requirements/", "state/", "seed/")
    if "auto_exception" not in data:
        data["auto_exception"] = ""
    if "editable" not in data:
        data["editable"] = ()
    if "auto_tests_dir" not in data:
        data["auto_tests_dir"] = "tests"
    if "mode" not in data:
        data["mode"] = "nova"
    if "deploy" not in data:
        data["deploy"] = "none"
    if "identity" not in data:
        name = str(data.get("project_name") or data.get("id") or pkg)
        data["identity"] = (
            f"你是 {name} 的世界监控器。{name} 是一个从种子孵化中的项目："
            "监控世界 → 把灵感变成需求 → 用测试与基准验证 → 由人验收合并。\n"
        )
    if "topic_rules" not in data:
        goal = str(data.get("goal") or "").strip()
        data["topic_rules"] = (
            "只挑选与该项目种子目标直接相关的条目写成可执行、可验收的需求卡；与本主题无关的条目一律忽略。\n"
            + (f"种子目标摘录：{goal[:400]}\n" if goal else "")
        )
    if "artisan_identity" not in data:
        name = str(data.get("project_name") or data.get("id") or pkg)
        data["artisan_identity"] = (
            f"你是 {name} 的 Artisan（执行工匠）。你根据需求卡和验收标准，为该项目编写代码与自动化测试。\n"
        )
    for key in (
        "frozen", "editable", "editable_prefixes", "readonly_patterns", "new_file_patterns", "new_file_globs", "diff_prefixes",
        "protected_prefixes", "github_watchlist", "arxiv_queries",
    ):
        if isinstance(data.get(key), list):
            data[key] = tuple(data[key])
    known = set(_field_defaults())
    return WorkspaceProfile(**{k: v for k, v in data.items() if k in known})


def registry_path(state_dir: Path | str) -> Path:
    return Path(state_dir) / REGISTRY_NAME


def load_registry(state_dir: Path | str) -> dict[str, Any]:
    try:
        data = json.loads(registry_path(state_dir).read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data.get("workspaces", {}) if isinstance(data, dict) else {}


def register_profile(state_dir: Path | str, profile_id: str, raw: dict[str, Any]) -> WorkspaceProfile:
    """Persist a profile into the registry and refresh the in-process cache."""
    rows = load_registry(state_dir)
    rows[profile_id] = raw
    path = registry_path(state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"workspaces": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    prof = _build({"id": profile_id, **raw})
    _CACHE[profile_id] = prof
    return prof


def get_profile(profile_id: str, state_dir: Path | str | None = None) -> WorkspaceProfile:
    if profile_id == DEFAULT_WORKSPACE_ID:
        return SELF_PROFILE
    cached = _CACHE.get(profile_id)
    if cached is not None:
        return cached
    rows = load_registry(state_dir) if state_dir else {}
    raw = rows.get(profile_id)
    if raw is None:
        raise ValueError(f"unknown workspace: {profile_id}")
    prof = _build({"id": profile_id, **raw})
    _CACHE[profile_id] = prof
    return prof


def current_id() -> str:
    return os.environ.get(WORKSPACE_ENV, "").strip() or DEFAULT_WORKSPACE_ID


def current() -> WorkspaceProfile:
    """Active profile for this process (env-selected once at import time of consumers)."""
    wid = current_id()
    if wid == DEFAULT_WORKSPACE_ID:
        return SELF_PROFILE
    if wid in _CACHE:
        return _CACHE[wid]
    # nova processes point state_dir at the shared control-plane ledger dir
    state_dir = os.environ.get("MOLT_STATE_DIR", "").strip()
    prof = get_profile(wid, state_dir or None)
    _CACHE[wid] = prof
    return prof
