"""Steward: task manager loop + LLM. Picks requirements from the Ledger, creates tasks for
Artisan, reviews finished tasks (machine tests + LLM verdict), merges passed code and requests
a self-deployment via the Ledger (Anchor performs the process switch).
"""

from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path
from typing import Any, Callable

from . import acceptance_check, experience, failure_taxonomy, internal_tasks, planner, proof_gate, repeat_failures, reviewers, revision_proposer, runtime_settings, sandbox, sizing, web_gate, world
from . import workspace as _workspace
from .budget import consume_daily as _consume_daily, tokens_exhausted
from .config import Settings
from .ledger import Ledger
from .verdict_evidence import check_verdict_evidence, repair_quotes
from .verifier_guard import flag_verification_bypass

_PROFILE = _workspace.current()

MAX_TASK_ATTEMPTS = 2


def _add_knowledge(
    led: Ledger,
    content: str,
    *,
    kind: str = "lesson",
    refs: str = "",
    log: Callable[[str], None] | None = None,
) -> None:
    """Write-loop knowledge via the B-03 gate; rejected writes are logged, never fatal."""
    if internal_tasks.is_internal_ref(refs) or internal_tasks.is_internal(content):
        if log is not None:
            log(f"[steward] knowledge write skipped for internal eval prefix: {refs[:80]}")
        return
    try:
        led.add_knowledge(content, kind=kind, refs=refs, source="steward")
    except ValueError as exc:
        if log is not None:
            log(f"[steward] knowledge write rejected: {type(exc).__name__}: {exc}")

# Epoch seconds until which Steward pauses after a merge (let Anchor switch versions).
_pause_until = 0.0

STEWARD_PLAN_SYSTEM = (
    "你是 Molt 的 Steward（任务管理者）。你的工作是把一条需求卡整理成给 Artisan 的工单简报。"
    "只返回一个 JSON 对象：{\"brief\": \"给执行者的中文简报：要做什么、改哪个文件/函数、测试怎么写、注意什么\"}。\n"
    "要求：具体、简短（<=200字），严格遵循需求卡的验收标准，不要扩大范围；"
    "工单必须是最小一步：最多改 2 个文件、总改动 ≤150 行、只新增 1 个 tests/auto/test_*.py 测试文件，若需求偏大只做最小可验收切片。\n"
    "Web 类工单（涉及 web/ 路径）：最多 5 个文件（组件、组件测试、web/src/i18n/zh-CN.json、en.json）、总改动 ≤260 行；"
    "新增测试放 web/src/components/<Name>.test.tsx（vitest + @testing-library/react，照现有 *.test.tsx 写法："
    "`import { renderApp } from \"@/test/render\"`、`import { server } from \"@/test/server\"`）；"
    "JSX 里不得写任何中文/英文文案字面量，一律 `const { t } = useI18n()` + `t(\"dot.key\")`，并在 zh-CN.json 与 en.json 同时加同一个 key；"
    "不得新增 npm 依赖、不得改 web/package.json、web 配置、web/e2e、web/src/test、既有 *.test.tsx、登录/用户/菜单页面。\n"
    "路径对齐：" + sandbox.PATH_RULE_TEXT + " 若需求卡验收标准点名了不允许的路径，简报里改写成允许路径下的等价实现并说明。"
)

STEWARD_SPLIT_SYSTEM = (
    "你是 Molt 的 Steward（任务管理者），负责把一条过大的需求拆成 2-4 个可以独立执行和验收的最小步需求。\n"
    "拆解规则：每个小步必须是单步小改动——最多 2 个改动点、最多 2 条可测试验收标准、总改动 ≤150 行、"
    "只新增 1 个 tests/auto/test_*.py 测试文件、只依赖标准库与项目现有代码；小步之间按先后顺序排列；"
    "不能把同一条验收标准原样留给多个小步；每个小步都能单独测试通过并单独上线。\n"
    "Web 类小步（涉及 web/ 路径）：新增测试放 web/src/components/<Name>.test.tsx，文案一律 t(\"key\") 且两个 i18n 字典同时加 key；"
    "不得新增 npm 依赖、不得改 web/package.json、web 配置、web/e2e、web/src/test、既有 *.test.tsx、登录/用户/菜单页面。\n"
    "路径对齐：" + sandbox.PATH_RULE_TEXT + " 小步的验收标准不得要求 evaluation/、docs/、scripts/ 等不可写路径，"
    "若验收标准要求修改不可写路径，必须改写成 " + _PROFILE.new_file_globs[0] + " 或 " + _PROFILE.new_file_globs[1] + " 下的等价可测试行为。\n"
    "只返回一个 JSON 对象：\n"
    '{"steps": [{"title": "小步标题（简短）", "motivation": "为什么做这一小步（1-2 句）", '
    '"acceptance": ["可测试的验收标准", "..."], "change_points": ["改动点1", "改动点2"], "priority": "high|medium|low"}]}\n'
    "步骤总数 2-4 个；至少给出 1 个测试验收标准。"
)

STEWARD_REVIEW_SYSTEM = (
    "你是 Molt 的 Steward（任务管理者），负责验收 Artisan 交回的结果。"
    "输入包含：需求卡验收标准、代码 diff 摘要、Artisan 自测输出、Steward 自己重跑的测试结果。"
    "只返回一个 JSON 对象：{\"satisfied\": true|false, \"summary\": \"验收结论（中文，<=120字，指出是否满足每条验收标准）\", "
    "\"items\": [{\"id\": \"E1\", \"artifact\": \"diff.patch\"|\"tests.log\", \"quote\": \"从该产物中逐字复制的原文片段\"}]}。\n"
    "证据规则：当 satisfied 为 true 时，items 至少给出 1 条证据；quote 必须是从 diff.patch 或 tests.log 原文逐字复制的片段"
    "（不得改写、不得编造），机器会逐字校验，未命中的证据将使本次验收直接不通过。\n"
    "引文注意事项：不要引用含耗时/随机数的行（如 'Ran 12 tests in 0.345s' 或时间戳），优先引用代码行和稳定输出"
    "（例如 'OK (skipped=3)'）；数字与标点必须原样照抄，不得四舍五入或改写。\n"
    "判定规则：只有验收标准里每一条都被 diff 和测试结果明确满足时 satisfied 才为 true；"
    "若 diff 与需求无关、测试缺失、或存在硬编码/取巧（如测试里写死期望），必须 false。\n"
    "路径规则：" + sandbox.PATH_RULE_TEXT + " 若验收标准原文点名了不允许的路径，但核心行为已在允许路径内等价实现"
    "且有测试覆盖，应判满足（路径差异不算不满足）；若核心行为缺失或测试未覆盖，必须 false。"
)


def _prio_rank(priority: str) -> int:
    return {"high": 0, "medium": 1, "low": 2}.get((priority or "").lower(), 1)


def consume_daily(settings: Any, led: Any, n: int = 1) -> bool:
    """Steward's share: the shared pool minus the scout reserve, and the daily token cap."""
    if tokens_exhausted(settings, led):
        return False
    return _consume_daily(settings, led, n, role="steward")


def _audit_budget_once(led: Ledger, task_id: int, scope: str, log: Callable[[str], None]) -> None:
    """One budget_exhausted event per task (the steward ticks every 2 s while waiting)."""
    rows = led.rows(
        "SELECT action FROM events WHERE entity = ? ORDER BY id DESC LIMIT 1", (f"task:{task_id}",)
    )
    if rows and rows[0]["action"] == "budget_exhausted":
        return
    led.audit("steward", "budget_exhausted", f"task:{task_id}", {"scope": scope})
    log(f"[steward] {scope} deferred for task #{task_id}: daily LLM budget exhausted")


def pick_next_requirement(led: Ledger) -> dict[str, Any] | None:
    """Deterministic pick: high priority first, then fewest acceptance criteria, then oldest."""
    rows = internal_tasks.filter_external_requirements(led.list_requirements(status="proposed", limit=200))
    if not rows:
        return None
    rows.sort(key=lambda row: (_prio_rank(row.get("priority", "")), len(row.get("acceptance") or []), row["id"]))
    return rows[0]


BRIEF_LLM_MIN_ACCEPTANCE = 3  # fewer criteria than this -> deterministic brief (no LLM call)


def _baseline_for_candidate(
    repo: Path, branch: str, baseline: dict[str, bool], candidate: dict[str, bool] | None = None
) -> dict[str, bool]:
    """Drop baseline tests whose module did not exist at the candidate's fork point.

    If the base branch advanced after the candidate branch was cut (another merge, a manual commit),
    tests added later are legitimately absent in the candidate; they must not count as regressions.
    """
    if not baseline or not branch:
        return baseline
    try:
        base = sandbox.git_ok(repo, "merge-base", "HEAD", branch)
        files = set(sandbox.git_ok(repo, "ls-tree", "-r", "--name-only", base, "tests").splitlines())
        head_files = set(sandbox.git_ok(repo, "ls-tree", "-r", "--name-only", "HEAD", "tests").splitlines())
    except Exception:
        return baseline
    if not base or not head_files:
        return baseline
    keep: dict[str, bool] = {}
    for tid, ok in baseline.items():
        if candidate is not None and tid in candidate:
            keep[tid] = ok  # the candidate ran it (pass or fail) -> always compare
            continue
        parts = str(tid).split(".")
        module = parts[1] if len(parts) > 1 and parts[0] == "tests" else parts[0]
        paths = (f"tests/{module}.py", f"tests/auto/{module}.py")
        if any(pth in head_files and pth not in files for pth in paths):
            continue  # test module was added to the base after this branch forked -> not a regression
        keep[tid] = ok
    return keep


def _merge_candidate_branch(repo: Path, branch: str) -> None:
    """Fast-forward the candidate branch; if the base moved ahead meanwhile, do a regular merge."""
    try:
        sandbox.git_ok(repo, "merge", "--ff-only", branch)
        return
    except RuntimeError:
        pass
    merged = sandbox.git(repo, "merge", "--no-edit", "--no-ff", "-m", f"merge {branch}", branch)
    if merged.returncode == 0:
        return
    sandbox.git(repo, "merge", "--abort")
    raise RuntimeError(f"merge {branch} failed: {(merged.stderr or merged.stdout).strip()[:300]}")


def write_brief(client: Any, requirement: dict[str, Any], log: Callable[[str], None]) -> str:
    fallback = "\n".join(f"- 验收: {item}" for item in requirement.get("acceptance") or [])
    try:
        raw = client.complete_json(
            STEWARD_PLAN_SYSTEM,
            "\n".join(
                [
                    f"需求 {requirement['req_id']}: {requirement['title']}",
                    "动机: " + requirement.get("motivation", ""),
                    "验收标准:",
                    "\n".join(f"- {item}" for item in requirement.get("acceptance") or []),
                ]
            ),
            temperature=0.2,
            max_tokens=600,
            reasoning_effort="low",
            purpose="dispatch",
        )
        brief = str(raw.get("brief", "")).strip() if isinstance(raw, dict) else ""
        if brief:
            return brief
    except Exception as exc:
        log(f"[steward] brief generation failed: {type(exc).__name__}: {exc}")
    return fallback


_FAILURE_LINE_RE = re.compile(
    r"^(FAIL|ERROR): |^FAILED \(|^Traceback \(most recent|^AssertionError\b|^\s+AssertionError: |^E\s{3}|^\s+assert "
)


def _trim_test_output(text: str, limit: int = 700) -> str:
    """Keep only real failure lines (unittest FAIL:/ERROR:, traceback, assert) from the test output.

    Deliberately anchored: a line like ``milestones: FAILED`` printed by some test is NOT a failure.
    """
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return ""
    key = [ln for ln in lines if _FAILURE_LINE_RE.match(ln)]
    body = "\n".join(key if key else lines)
    return body if len(body) <= limit else body[-limit:]


def review_with_llm(
    client: Any,
    requirement: dict[str, Any],
    task: dict[str, Any],
    diff_text: str,
    test_output: str,
    log: Callable[[str], None],
) -> dict[str, Any]:
    user = "\n".join(
        [
            f"需求 {requirement['req_id']}: {requirement['title']}",
            "验收标准:",
            "\n".join(f"- {item}" for item in requirement.get("acceptance") or []),
            "工单: " + task.get("instructions", "")[:400],
            "路径红线: " + sandbox.PATH_RULE_TEXT,
            "代码 DIFF:",
            diff_text[:2500],
            "测试输出:",
            _trim_test_output(test_output),
        ]
    )
    try:
        if hasattr(client, "bind"):
            client.bind(task_id=task.get("id"))
        raw = client.complete_json(STEWARD_REVIEW_SYSTEM, user, temperature=0.0, max_tokens=700, reasoning_effort="low", purpose="review")
        if isinstance(raw, dict) and isinstance(raw.get("satisfied"), bool):
            items: list[dict[str, str]] = []
            raw_items = raw.get("items")
            if isinstance(raw_items, list):
                for index, item in enumerate(raw_items[:8]):
                    if not isinstance(item, dict):
                        continue
                    quote = str(item.get("quote", "") or "")
                    if not quote:
                        continue
                    items.append(
                        {
                            "id": str(item.get("id") or f"E{index + 1}"),
                            "artifact": str(item.get("artifact") or ""),
                            "quote": quote[:500],
                        }
                    )
            return {"satisfied": raw["satisfied"], "summary": str(raw.get("summary", ""))[:400], "items": items}
    except Exception as exc:
        log(f"[steward] review LLM failed: {type(exc).__name__}: {exc}")
    return {"satisfied": False, "summary": "review unavailable", "items": []}


def collect_artifact_texts(led: Ledger, task_id: int, diff_text: str, test_output: str) -> dict[str, str]:
    """Collect artifact texts (by file name) used to verify verdict evidence quotes verbatim."""
    texts: dict[str, str] = {}
    for row in led.artifacts_for_task(task_id):
        path = Path(str(row.get("path") or ""))
        if not path.name:
            continue
        try:
            texts[path.name] = path.read_text(encoding="utf-8")[:200_000]
        except OSError:
            continue
    if diff_text:
        texts.setdefault("diff.patch", diff_text[:200_000])
    texts.setdefault("tests.log", test_output[:200_000])
    return texts


def show_requirement(led: Ledger, task: dict[str, Any]) -> dict[str, Any]:
    requirement = led.rows("SELECT * FROM requirements WHERE id = ?", (task["requirement_id"],))[0]
    requirement["acceptance"] = json.loads(requirement.get("acceptance_json") or "[]")
    requirement["change_points"] = json.loads(requirement.get("change_points_json") or "[]")
    return requirement


def create_task_for_requirement(
    settings: Settings,
    repo: Path,
    led: Ledger,
    requirement: dict[str, Any],
    client: Any,
    log: Callable[[str], None],
    feedback: str = "",
    workspace_id: str | None = None,
) -> int:
    sandbox.set_activity(
        led,
        "steward",
        f"为需求 {requirement['req_id']} 生成工单简报（LLM）",
        detail=requirement["title"][:100],
        phase="planning",
        req_id=requirement["req_id"],
        workspace_id=workspace_id,
    )
    items = requirement.get("acceptance") or []
    if feedback or len(items) < BRIEF_LLM_MIN_ACCEPTANCE:
        brief = "\n".join(f"- 验收: {item}" for item in items)
        log(f"[steward] dispatch brief uses deterministic fallback (simple/retry card) for {requirement['req_id']}")
    elif consume_daily(settings, led):
        brief = write_brief(client, requirement, log)
    else:
        brief = "\n".join(f"- 验收: {item}" for item in items)
        log(f"[steward] dispatch brief uses deterministic fallback (LLM budget exhausted) for {requirement['req_id']}")
    acceptance = "\n".join(f"- {item}" for item in requirement.get("acceptance") or [])
    instructions = f"需求 {requirement['req_id']}: {requirement['title']}\n\nSteward 简报:\n{brief}\n\n验收标准:\n{acceptance}"
    if feedback:
        instructions += f"\n\n上一次失败反馈:\n{feedback[-1200:]}"
    hints = repeat_failures.hint_block(led)
    if hints:
        instructions += f"\n\n{hints}"
        led.audit(
            "steward",
            "repeat_failure_hint",
            f"req:{requirement['req_id']}",
            {"chars": len(hints), "classes": [c["failure_class"] for c in repeat_failures.repeated_classes(led)]},
        )
    task_id = led.add_task(requirement["id"], requirement["title"], instructions, workspace_id=workspace_id)
    led.set_requirement_status(requirement["req_id"], "building")
    led.audit(
        "steward",
        "task_created",
        f"task:{task_id}",
        {"req_id": requirement["req_id"], "title": requirement["title"]},
        workspace_id=workspace_id,
    )
    log(f"[steward] created task #{task_id} for {requirement['req_id']}: {requirement['title'][:60]}")
    sandbox.set_activity(
        led,
        "steward",
        f"已派发任务 #{task_id}，等待工匠领取",
        detail=f"{requirement['req_id']} {requirement['title'][:90]}",
        phase="dispatched",
        task_id=task_id,
        req_id=requirement["req_id"],
        workspace_id=workspace_id,
    )
    return task_id


def split_with_llm(client: Any, requirement: dict[str, Any], log: Callable[[str], None]) -> list[dict[str, Any]]:
    user = "\n".join(
        [
            f"需求 {requirement['req_id']}: {requirement['title']}",
            "动机: " + requirement.get("motivation", ""),
            "验收标准:",
            "\n".join(f"- {item}" for item in requirement.get("acceptance") or []),
            "改动点:",
            "\n".join(f"- {item}" for item in requirement.get("change_points") or []) or "- (未给出)",
            "路径红线: " + sandbox.PATH_RULE_TEXT,
        ]
    )
    try:
        raw = client.complete_json(STEWARD_SPLIT_SYSTEM, user, temperature=0.2, max_tokens=2000, reasoning_effort="low", purpose="split")
        steps = raw.get("steps") if isinstance(raw, dict) else None
        if isinstance(steps, list):
            clean: list[dict[str, Any]] = []
            for step in steps:
                if not isinstance(step, dict):
                    continue
                title = str(step.get("title", "")).strip()[:160]
                acceptance = [str(x).strip()[:300] for x in (step.get("acceptance") or []) if str(x).strip()][: sizing.MAX_ACCEPTANCE]
                change_points = [str(x).strip()[:200] for x in (step.get("change_points") or []) if str(x).strip()][: sizing.MAX_CHANGE_POINTS]
                if not title or not acceptance:
                    continue
                priority = str(step.get("priority", "medium")).lower()
                if priority not in ("high", "medium", "low"):
                    priority = "medium"
                clean.append(
                    {
                        "title": title,
                        "motivation": str(step.get("motivation", "")).strip()[:1000],
                        "acceptance": acceptance,
                        "change_points": change_points,
                        "priority": priority,
                    }
                )
            if clean:
                return clean[:4]
    except Exception as exc:
        log(f"[steward] split LLM failed: {type(exc).__name__}: {exc}")
    # fallback: smallest slice = first acceptance criterion only
    acceptance = requirement.get("acceptance") or []
    change_points = requirement.get("change_points") or []
    first_acceptance = acceptance[0] if acceptance else f"为 {requirement['title']} 新增最小实现并通过 unittest"
    return [
        {
            "title": f"{requirement['title']}（最小切片）"[:150],
            "motivation": requirement.get("motivation", ""),
            "acceptance": [first_acceptance],
            "change_points": change_points[:1] or [f"{_PROFILE.src_dir}/planner.py"],
            "priority": requirement.get("priority", "medium"),
        }
    ]


def split_requirement(
    settings: Settings,
    repo: Path,
    led: Ledger,
    requirement: dict[str, Any],
    client: Any,
    log: Callable[[str], None],
) -> list[str]:
    """Size gate action: split an oversized requirement into small step requirements."""
    report = sizing.size_report(requirement)
    machine = revision_proposer.ProposalStateMachine(led)
    key = f"split:{requirement['req_id']}"
    claim = machine.try_begin(key, payload={"parent": requirement["req_id"]})
    if not claim.get("allowed"):
        led.audit(
            "steward",
            "proposal_refused",
            f"requirement:{requirement['req_id']}",
            {"key": key, "reason": claim.get("reason", ""), "generation": claim.get("generation", 0)},
        )
        log(f"[steward] split proposal refused for {requirement['req_id']}: {claim.get('reason')}")
        return []
    proposal_id = int(claim["proposal_id"])
    machine.transition(proposal_id, "evaluating", expected="proposed")
    sandbox.set_activity(
        led,
        "steward",
        f"需求 {requirement['req_id']} 过大（{'；'.join(report['reasons'])}），LLM 拆分为小步",
        detail=requirement["title"][:100],
        phase="splitting",
        req_id=requirement["req_id"],
    )
    if not consume_daily(settings, led):
        machine.transition(proposal_id, "rejected", expected="evaluating")
        led.audit("steward", "budget_exhausted", f"requirement:{requirement['req_id']}", {"scope": "split"})
        log(f"[steward] split deferred for {requirement['req_id']}: daily LLM budget exhausted")
        return []
    steps = split_with_llm(client, requirement, log)
    settings.requirements_dir.mkdir(parents=True, exist_ok=True)
    created: list[str] = []
    for idx, step in enumerate(steps, 1):
        base_id = f"{requirement['req_id']}-s{idx}"
        req_id = base_id
        suffix = 2
        while led.rows("SELECT 1 FROM requirements WHERE req_id = ?", (req_id,)):
            req_id = f"{base_id}-{suffix}"
            suffix += 1
        payload = {
            "req_id": req_id,
            "title": step["title"],
            "source": f"{sizing.SPLIT_SOURCE_PREFIX}{requirement['req_id']}",
            "source_url": requirement.get("source_url", ""),
            "priority": step.get("priority") or requirement.get("priority", "medium"),
            "status": "proposed",
            "node_id": requirement.get("node_id", ""),
            "motivation": (step.get("motivation") or requirement.get("motivation", ""))[:1200],
            "acceptance": step["acceptance"],
            "change_points": step["change_points"],
        }
        md_path = settings.requirements_dir / f"{req_id}-{planner.slugify(step['title'])}.md"
        md_path.write_text(planner.render_markdown(payload, req_id), encoding="utf-8")
        payload["md_path"] = str(md_path)
        led.add_requirement(payload)
        led.audit(
            "steward",
            "requirement_split_child",
            f"requirement:{req_id}",
            {
                "parent": requirement["req_id"],
                "title": step["title"],
                "acceptance": len(step["acceptance"]),
                "change_points": len(step["change_points"]),
            },
        )
        created.append(req_id)
    led.set_requirement_status(requirement["req_id"], "split")
    machine.update_payload(proposal_id, {"parent": requirement["req_id"], "children": created})
    machine.transition(proposal_id, "evaluated_pass", expected="evaluating")
    led.audit(
        "steward",
        "requirement_split",
        f"requirement:{requirement['req_id']}",
        {"children": created, "reasons": report["reasons"], "proposal_id": proposal_id, "generation": claim.get("generation", 0)},
    )
    _add_knowledge(
        led,
        f"需求 {requirement['req_id']} 过大（{'；'.join(report['reasons'])}），已拆成 {len(created)} 个小步需求: {', '.join(created)}",
        kind="lesson",
        refs=requirement["req_id"],
        log=log,
    )
    log(f"[steward] split {requirement['req_id']} into {created}")
    return created


def _failed_task_count(led: Ledger, requirement_id: int) -> int:
    rows = led.rows(
        "SELECT COUNT(*) AS n FROM tasks WHERE requirement_id = ? AND status IN ('failed', 'rejected')",
        (requirement_id,),
    )
    return int(rows[0]["n"])


def _worktree_test_runner(worktree: Path) -> Callable[[str], tuple[bool, str]]:
    """Run one test file inside the worktree via a subprocess (W-03 sampled recheck)."""
    import os
    import subprocess
    import sys

    def run(name: str) -> tuple[bool, str]:
        rel = str(name).replace("\\", "/")
        path = worktree / rel
        if not path.is_file():
            return False, f"test file not found: {rel}"
        env = dict(os.environ)
        env["PYTHONPATH"] = str(worktree / "src")
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        start_dir = Path(rel).parent.as_posix()
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "unittest", "discover", "-s", start_dir, "-p", path.name],
                cwd=str(worktree),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
        except Exception as exc:
            return False, f"{type(exc).__name__}: {exc}"
        out = (proc.stdout or "") + (proc.stderr or "")
        return proc.returncode == 0, out[-2000:]

    return run


def _baseline_file(settings: Settings, version: str) -> Path:
    safe = version.replace("/", "-").replace("\\", "-").replace(":", "-")
    from . import workspace as _ws

    wid = _ws.current_id()
    name = f"{safe}.json" if wid == "self" else f"{wid}-{safe}.json"
    return Path(settings.state_dir) / "baselines" / name


def _load_baseline(settings: Settings, version: str) -> dict[str, bool] | None:
    path = _baseline_file(settings, version)
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None
    if not isinstance(raw, dict):
        return None
    return {str(key): bool(value) for key, value in raw.items()}


def _save_baseline(settings: Settings, version: str, results: dict[str, bool]) -> None:
    path = _baseline_file(settings, version)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")


def _ensure_baseline_suite(
    settings: Settings, repo: Path, led: Ledger, log: Callable[[str], None]
) -> dict[str, bool] | None:
    """Cached full-suite results of the active version (baseline for the regression guard)."""
    active = led.get_meta("active_version", "")
    if not active:
        return None
    cached = _load_baseline(settings, active)
    if cached is not None:
        return cached
    src = sandbox.version_src(repo, active)
    if not (src / "molt").is_dir():
        return None
    try:
        from . import regression

        results = regression.run_suite(repo, src_dir=src)
    except Exception as exc:
        log(f"[steward] baseline suite unavailable for {active}: {type(exc).__name__}: {exc}")
        return None
    if results is None:
        return None
    _save_baseline(settings, active, results)
    return results


def review_task(
    settings: Settings,
    repo: Path,
    led: Ledger,
    task: dict[str, Any],
    client: Any,
    log: Callable[[str], None],
) -> dict[str, Any]:
    requirement = show_requirement(led, task)
    worktree = Path(task["worktree"]) if task.get("worktree") else Path()
    branch = task.get("branch", "")
    sandbox.set_activity(
        led,
        "steward",
        f"验收任务 #{task['id']}：复跑测试",
        detail=f"{requirement['req_id']} {requirement['title'][:90]}",
        phase="testing",
        task_id=task["id"],
        req_id=requirement["req_id"],
    )

    checks: dict[str, Any]
    if not worktree.is_dir():
        checks = {"ok": False, "output": "worktree missing", "step": "worktree"}
        diff_text = ""
    else:
        checks = sandbox.run_checks(worktree)
        diff_text = sandbox.git(worktree, "show", "HEAD", "--format=").stdout
    guard_markers = flag_verification_bypass(diff_text) if diff_text else []
    verdict: dict[str, Any]
    unverified: list[str] = []
    recheck_info: dict[str, Any] | None = None
    regression_info: dict[str, Any] | None = None
    proof: dict[str, Any] | None = None
    if not guard_markers and checks["ok"] and worktree.is_dir() and branch:
        try:
            proof = proof_gate.check(led, repo, task, branch, worktree, log=log)
        except Exception as exc:
            log(f"[steward] proof gate skipped for task #{task['id']}: {type(exc).__name__}: {exc}")
            proof = None
    proof_reason = str((proof or {}).get("reason", "")) if proof and not proof.get("ok", True) else ""
    missing_new = acceptance_check.missing_new_paths(
        requirement.get("acceptance") or [], world.extract_changed_files(diff_text or "")
    )
    second_rejected = False
    web_report: dict[str, Any] | None = None
    if not guard_markers and checks["ok"] and worktree.is_dir() and branch:
        try:
            web_report = web_gate.check(led, repo, task, branch, worktree, diff_text or "", log=log)
        except Exception as exc:
            log(f"[steward] web gate skipped for task #{task['id']}: {type(exc).__name__}: {exc}")
            try:
                led.audit(
                    "steward",
                    "web_gate_error",
                    f"task:{task['id']}",
                    {"error": f"{type(exc).__name__}: {exc}"[:200]},
                )
            except Exception:
                pass
            web_report = None
    web_reason = str((web_report or {}).get("reason", "")) if web_report and not web_report.get("ok", True) else ""
    if guard_markers:
        verdict = {
            "satisfied": False,
            "summary": f"反作弊 diff 守卫命中: {', '.join(guard_markers)}"[:400],
            "items": [],
        }
        log(f"[steward] diff guard rejected task #{task['id']}: {guard_markers}")
    elif missing_new:
        verdict = {
            "satisfied": False,
            "summary": f"验收标准要求新增的文件未出现在 diff 中: {', '.join(missing_new)}"[:400],
            "items": [],
        }
        log(f"[steward] acceptance precheck rejected task #{task['id']}: missing={missing_new}")
        led.audit("steward", "acceptance_precheck_failed", f"task:{task['id']}", {"missing": missing_new})
    elif proof_reason:
        verdict = {"satisfied": False, "summary": ("证明门拒绝: " + proof_reason)[:400], "items": []}
        log(f"[steward] proof gate rejected task #{task['id']}: {proof_reason[:200]}")
    elif web_reason:
        verdict = {"satisfied": False, "summary": ("Web 门拒绝: " + web_reason)[:400], "items": []}
        log(f"[steward] web gate rejected task #{task['id']}: {web_reason[:200]}")
    else:
        if not consume_daily(settings, led):
            _audit_budget_once(led, task["id"], "review", log)
            return {"status": "deferred", "task_id": task["id"], "reason": "budget_exhausted"}
        sandbox.set_activity(
            led,
            "steward",
            f"验收任务 #{task['id']}：LLM 按验收标准判定",
            detail=f"测试{'通过' if checks['ok'] else '未通过'} · {requirement['req_id']}",
            phase="reviewing",
            task_id=task["id"],
            req_id=requirement["req_id"],
        )
        verdict = review_with_llm(client, requirement, task, diff_text or "(no diff)", checks["output"], log)
        artifacts = collect_artifact_texts(led, task["id"], diff_text, checks["output"])
        unverified = check_verdict_evidence(verdict, artifacts)
        if unverified and checks["ok"]:
            repaired = repair_quotes(verdict, artifacts)
            if repaired:
                still = check_verdict_evidence(verdict, artifacts)
                log(f"[steward] evidence quote repaired for task #{task['id']}: {repaired} still={still}")
                led.audit(
                    "steward",
                    "evidence_quote_repaired",
                    f"task:{task['id']}",
                    {"repaired": repaired, "still_unverified": still},
                )
                unverified = still
        if unverified:
            log(f"[steward] verdict evidence rejected for task #{task['id']}: unverified={unverified}")
            verdict = {
                "satisfied": False,
                "summary": (f"证据引文未在产物中逐字命中: {', '.join(unverified)}；{verdict['summary']}" )[:400],
                "items": verdict.get("items", []),
            }
    log(f"[steward] review task #{task['id']} tests_ok={checks['ok']} llm_satisfied={verdict['satisfied']} :: {verdict['summary'][:100]}")
    passed = checks["ok"] and verdict["satisfied"]

    # F-021: independent second opinion before any expensive post-checks (it can only reject).
    if passed and checks["ok"] and runtime_settings.get_bool(led, "review.second_opinion", True):
        if consume_daily(settings, led):
            second = reviewers.second_opinion(client, requirement, task, diff_text or "(no diff)", checks["output"], log)
            led.audit(
                "steward",
                "second_opinion",
                f"task:{task['id']}",
                {
                    "available": bool(second.get("available")),
                    "satisfied": bool(second.get("satisfied")),
                    "summary": str(second.get("summary", ""))[:200],
                    "concerns": list(second.get("concerns") or [])[:5],
                },
            )
            if second.get("available") and not second.get("satisfied"):
                second_rejected = True
                detail = str(second.get("summary", "")) or "; ".join(str(c) for c in (second.get("concerns") or []))
                verdict = {
                    "satisfied": False,
                    "summary": ("第二意见拒绝: " + detail)[:400],
                    "items": verdict.get("items", []),
                }
                passed = False
                log(f"[steward] second opinion rejected task #{task['id']}: {detail[:160]}")
        else:
            _audit_budget_once(led, task["id"], "review", log)

    # W-03: sampled test recheck in the worktree before merging
    if passed and worktree.is_dir():
        changed_files = world.extract_changed_files(diff_text)
        recheck = world.accept_verdict(
            {
                "passed": True,
                "output": f"{verdict.get('summary', '')}\n{checks['output']}",
                "evidence": [],
            },
            changed_files=changed_files,
            run_test=_worktree_test_runner(worktree),
        )
        recheck_info = recheck["verdict"].get("recheck")
        if not recheck["merged"]:
            failed_tests = [
                str(item.get("test", "unknown"))
                for item in (recheck_info or {}).get("results", [])
                if not item.get("ok")
            ]
            log(f"[steward] recheck failed for task #{task['id']}: {failed_tests}")
            verdict = {
                "satisfied": False,
                "summary": f"抽查重跑失败: {', '.join(failed_tests) or 'unknown'}；{verdict['summary']}"[:400],
                "items": verdict.get("items", []),
            }
            passed = False

    # W-07: regression guard against the active version baseline before merging.
    # Only host (deploy=anchor) has anchored version snapshots/baselines; incubated instances
    # merge straight to main and are covered by the worktree test suite above.
    if passed and worktree.is_dir() and _PROFILE.deploy == "anchor":
        try:
            from . import regression

            baseline = _ensure_baseline_suite(settings, repo, led, log)
            if baseline is not None:
                candidate = regression.run_suite(worktree)
                baseline = _baseline_for_candidate(repo, branch, baseline, candidate)
                regression_info = regression.regression_guard(baseline, candidate)
                if regression_info.get("regressed"):
                    failed_names = [str(name) for name in regression_info.get("failed", [])]
                    log(f"[steward] regression guard rejected task #{task['id']}: {failed_names[:5]}")
                    verdict = {
                        "satisfied": False,
                        "summary": f"回归守卫拒绝: 基线已通过测试在候选失败: {', '.join(failed_names[:5])}"[:400],
                        "items": verdict.get("items", []),
                    }
                    passed = False
        except Exception as exc:
            log(f"[steward] regression guard skipped for task #{task['id']}: {type(exc).__name__}: {exc}")

    if not passed:
        if guard_markers:
            reason = verdict["summary"] or "verification bypass flagged"
        elif not checks["ok"]:
            reason = "tests failed"
        else:
            reason = verdict["summary"] or "requirements not satisfied"
        if worktree.is_dir():
            sandbox.remove_worktree(repo, worktree, branch)
        failure_class = failure_taxonomy.classify_task(
            reason,
            tests_ok=checks["ok"],
            guard_markers=guard_markers,
            recheck_failed=bool(
                recheck_info
                and recheck_info.get("rechecked")
                and any(not item.get("ok") for item in (recheck_info.get("results") or []))
            ),
            regression_failed=(regression_info or {}).get("failed") if regression_info else None,
            gate_failed=bool(guard_markers or proof_reason or web_reason or missing_new or second_rejected),
        )
        led.update_task(
            task["id"],
            status="rejected",
            failure_class=failure_class,
            verdict=verdict["summary"][:400],
            result_summary=f"rejected: {reason}"[:500],
            worktree="",
            branch="",
        )
        led.audit(
            "steward",
            "task_rejected",
            f"task:{task['id']}",
            {
                "req_id": requirement["req_id"],
                "reason": reason[:200],
                "evidence_unverified": unverified,
                "evidence_items": verdict.get("items", [])[:8],
                "guard_markers": guard_markers,
                "recheck": recheck_info,
                "regression_failed": (regression_info or {}).get("failed") if regression_info else None,
                "failure_class": failure_class,
            },
        )
        try:
            experience.record_episode(
                led,
                f"任务 #{task['id']} 被拒：{reason[:200]}",
                key=f"req:{requirement['req_id']}",
                evidence_id=f"task:{task['id']}",
                source="steward",
            )
        except Exception as exc:
            log(f"[steward] experience record failed: {type(exc).__name__}: {exc}")
        attempts_left = MAX_TASK_ATTEMPTS - _failed_task_count(led, requirement["id"])
        if attempts_left > 0:
            create_task_for_requirement(settings, repo, led, requirement, client, log, feedback=f"{reason}\n{checks['output'][-800:]}")
        else:
            led.set_requirement_status(requirement["req_id"], "blocked")
            try:
                experience.record_episode(
                    led,
                    f"{requirement['req_id']} 经 {MAX_TASK_ATTEMPTS} 次尝试仍失败，已阻塞。最后原因: {reason[:200]}",
                    key=f"req:{requirement['req_id']}",
                    evidence_id=f"blocked:task:{task['id']}",
                    source="steward",
                )
            except Exception as exc:
                log(f"[steward] experience record failed: {type(exc).__name__}: {exc}")
            led.audit("steward", "requirement_blocked", f"requirement:{requirement['req_id']}", {"reason": reason[:200]})
            log(f"[steward] requirement {requirement['req_id']} blocked after {MAX_TASK_ATTEMPTS} attempts")
        return {"status": "rejected", "task_id": task["id"], "reason": reason}

    # passed -> merge fast-forward, tag, snapshot, request deployment
    sandbox.set_activity(
        led,
        "steward",
        f"合并任务 #{task['id']} 并请求部署新版本",
        detail=f"{requirement['req_id']} {requirement['title'][:90]}",
        phase="merging",
        task_id=task["id"],
        req_id=requirement["req_id"],
    )
    commit = sandbox.git_ok(repo, "rev-parse", branch)
    _merge_candidate_branch(repo, branch)
    built_out = str((web_report or {}).get("built_out") or "")
    if built_out and Path(built_out).is_dir():
        try:
            target = Path(repo) / "web" / "out"
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(built_out, target)
            led.audit("steward", "web_out_published", f"task:{task['id']}", {"built_out": built_out[:200]})
        except Exception as exc:
            log(f"[steward] web/out publish skipped: {type(exc).__name__}: {exc}")
    tag = f"v-{requirement['req_id']}-t{task['id']}".replace("/", "-")
    sandbox.git_ok(repo, "tag", "-f", "-a", tag, "-m", f"{requirement['req_id']} — {requirement['title']}"[:200])
    is_anchor_deploy = _PROFILE.deploy == "anchor"
    if is_anchor_deploy:
        sandbox.snapshot_src(repo, tag)
        active = led.get_meta("active_version", "")
        led.set_meta("pending_version", tag)
        led.set_meta("pending_previous", active or led.get_meta("previous_version", ""))
        led.set_meta("pending_req", requirement["req_id"])
    else:
        # nova instances: merging into the instance repo IS the release; no global
        # snapshot and never the shared pending_version that the self Anchor watches.
        active = ""
    led.set_requirement_status(requirement["req_id"], "deployed")
    led.update_task(
        task["id"],
        status="merged",
        verdict=verdict["summary"][:400],
        result_summary=f"merged {commit[:10]} tag {tag}",
        worktree="",
        branch="",
    )
    led.audit(
        "steward",
        "deploy_requested" if is_anchor_deploy else "instance_merged",
        f"version:{tag}",
        {
            "req_id": requirement["req_id"],
            "commit": commit,
            "previous": active,
            "task_id": task["id"],
            "feature": requirement["title"],
            "verdict": verdict["summary"][:200],
        },
    )
    _add_knowledge(
        led,
        f"已部署 {tag}: {requirement['req_id']} - {requirement['title']}；验收: {verdict['summary'][:160]}",
        kind="deployment",
        refs=requirement["req_id"],
        log=log,
    )
    log(f"[steward] merged task #{task['id']} -> {tag} (commit {commit[:10]}), requested deploy")
    if worktree.is_dir():
        sandbox.remove_worktree(repo, worktree, branch)
    return {"status": "merged", "task_id": task["id"], "tag": tag, "commit": commit}


def tick(
    settings: Settings,
    repo: Path,
    led: Ledger,
    client: Any,
    log: Callable[[str], None],
) -> dict[str, Any]:
    sandbox.write_heartbeat(led, "steward")
    result: dict[str, Any] = {"action": "idle"}
    now = time.time()
    global _pause_until
    if _pause_until > now:
        sandbox.set_activity(
            led,
            "steward",
            "等待锚切换新版本…",
            detail=f"约 {int(_pause_until - now)} 秒后继续巡检",
            phase="pausing",
        )
        return result
    leased = led.list_tasks(status="leased", limit=5)
    if leased:
        sandbox.set_activity(
            led,
            "steward",
            f"巡检中：工匠正在执行任务 #{leased[0]['id']}",
            detail=f"{leased[0]['assignee'] or '工匠'} · {leased[0]['title'][:90]}",
            phase="waiting_worker",
            task_id=leased[0]["id"],
        )
    else:
        sandbox.set_activity(led, "steward", "空闲：等待新需求或工匠交回任务", phase="idle")

    released = led.release_expired_leases()
    if released:
        log(f"[steward] requeued expired leases: {released}")
    try:
        promoted = experience.promote_pending(led)
        if promoted:
            log(f"[steward] promoted experience layers: {[item['key'] for item in promoted]}")
    except Exception as exc:
        log(f"[steward] experience promotion skipped: {type(exc).__name__}: {exc}")

    deploy_failed = led.get_meta("deploy_failed", "")
    if deploy_failed:
        failed_req = led.get_meta("deploy_failed_req", "")
        led.set_meta("deploy_failed", "")
        led.set_meta("deploy_failed_req", "")
        if failed_req:
            led.set_requirement_status(failed_req, "blocked")
            _add_knowledge(
                led,
                f"部署 {deploy_failed} 健康检查失败已回滚（需求 {failed_req}）",
                kind="lesson",
                refs=failed_req,
                log=log,
            )
            led.audit("steward", "deploy_failed_handled", f"version:{deploy_failed}", {"req_id": failed_req})
            log(f"[steward] deploy failed for {deploy_failed}; blocked {failed_req}")

    # 1) review finished (done) tasks
    for task in led.list_tasks(status="done", limit=10):
        req_rows = led.rows("SELECT req_id, title, source FROM requirements WHERE id = ?", (task["requirement_id"],))
        if req_rows and internal_tasks.is_internal_row(req_rows[0]):
            led.update_task(task["id"], status="cancelled", result_summary="internal eval task skipped")
            led.audit("steward", "internal_task_skipped", f"task:{task['id']}", {"req_id": req_rows[0]["req_id"]})
            log(f"[steward] skipped internal eval task #{task['id']} ({req_rows[0]['req_id']})")
            continue
        outcome = review_task(settings, repo, led, task, client, log)
        if outcome.get("status") == "merged":
            _pause_until = time.time() + 25  # give Anchor time to switch versions
        return {"action": "reviewed", "task_id": task["id"], "outcome": outcome}

    # 2) keep building requirements supplied with a task (retry after rejection sets no open task)
    for requirement in led.list_requirements(status="building", limit=10):
        if internal_tasks.is_internal_row(requirement):
            continue
        if led.open_task_for_requirement(requirement["id"]) is None:
            failed = [t for t in led.list_tasks(limit=200) if t["requirement_id"] == requirement["id"] and t["status"] in ("failed", "rejected")]
            if len(failed) >= MAX_TASK_ATTEMPTS:
                led.set_requirement_status(requirement["req_id"], "blocked")
                _add_knowledge(
                    led,
                    f"{requirement['req_id']} 连续失败 {len(failed)} 次，阻塞",
                    kind="lesson",
                    refs=requirement["req_id"],
                    log=log,
                )
                continue
            feedback = failed[-1].get("result_summary", "") if failed else ""
            create_task_for_requirement(settings, repo, led, requirement, client, log, feedback=feedback)
            return {"action": "task_recreated", "req_id": requirement["req_id"]}

    # 3) pick a new proposed requirement if nothing is in flight
    open_tasks = led.list_tasks(status=("queued", "leased", "done"), limit=10)
    if not open_tasks:
        picked = pick_next_requirement(led)
        if picked:
            if sizing.needs_split(picked):
                children = split_requirement(settings, repo, led, picked, client, log)
                return {"action": "requirement_split", "req_id": picked["req_id"], "children": children}
            create_task_for_requirement(settings, repo, led, picked, client, log)
            return {"action": "task_created", "req_id": picked["req_id"]}
    return result


def steward_forever(
    settings: Settings,
    repo: Path | None = None,
    *,
    client: Any | None = None,
    log: Callable[[str], None] | None = None,
    interval: float = 2.0,
) -> None:
    log = log or (lambda message: print(message, flush=True))
    repo = repo or settings.repo_root
    if client is None:
        from .llm import LLMClient, ledger_trace_sink

        client = LLMClient(settings, role="steward", trace=ledger_trace_sink(settings.ledger_path))
    led = Ledger(settings.ledger_path)
    sandbox.start_heartbeat_thread(settings.ledger_path, "steward")
    log(f"[steward] started pid={__import__('os').getpid()} repo={repo}")
    try:
        while True:
            sandbox.write_heartbeat(led, "steward")
            if not runtime_settings.get_bool(led, "steward.enabled", True):
                sandbox.set_activity(
                    led,
                    "steward",
                    "系统设置已暂停任务管理与验收（Steward 暂停）",
                    detail="在控制台「系统设置」中重新开启后将恢复巡检",
                    phase="paused",
                )
                time.sleep(interval)
                continue
            try:
                tick(settings, repo, led, client, log)
            except Exception as exc:
                log(f"[steward] tick error: {type(exc).__name__}: {exc}")
            time.sleep(interval)
    finally:
        led.close()
