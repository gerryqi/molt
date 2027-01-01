"""Artisan: worker process. Leases queued tasks from the Ledger, edits Molt's own code in a git
worktree with the LLM, runs tests, and reports the result back to the Ledger for Steward.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any, Callable

from . import failure_taxonomy, memory_gate, planner, prompt_budget, runtime_settings, sandbox
from . import workspace as _workspace
from .budget import daily_budget, role_cap, tokens_exhausted
from .config import Settings
from .ledger import Ledger
from .memory_links import record_link

_PROFILE = _workspace.current()

KNOWLEDGE_SCAN_LIMIT = 20
KNOWLEDGE_MAX_ITEMS = 5
KNOWLEDGE_MAX_CHARS = 400
KNOWLEDGE_TOTAL_CHARS = 1500

_EDITABLE_TEXT = ", ".join(sandbox.EDITABLE_FILES) or (
    f"{_PROFILE.src_dir}/*.py 与 {_PROFILE.auto_tests_dir}/test_*.py"
)
_NEW_FILE_EXAMPLE = (
    '{"reflection": "简短分析", "edits": [{"path": "'
    + _PROFILE.src_dir
    + '/xxx.py", "find": "原文精确片段", "replace": "替换后"}], '
    + '"new_files": {"'
    + _PROFILE.new_file_globs[1].replace("*", "xxx")
    + '": "完整文件内容"}}\n'
    if _PROFILE.mode == "self"
    else '{"reflection": "简短分析", "edits": [], "new_files": {"'
    + _PROFILE.src_dir
    + '/xxx.py": "完整文件内容", "'
    + _PROFILE.new_file_globs[1].replace("*", "xxx")
    + '": "完整文件内容"}}\n'
)
_NEW_FILES_LIMIT = (
    "new_files 最多 1 个测试文件"
    if _PROFILE.mode == "self"
    else "new_files 最多 2 个文件（可 1 个源码 + 1 个测试）"
)

ARTISAN_SYSTEM = (
    _PROFILE.artisan_identity
    + "只返回一个 JSON 对象：\n"
    + _NEW_FILE_EXAMPLE
    + "规则：\n"
    + "- 只能编辑现有文件: "
    + _EDITABLE_TEXT
    + "\n"
    "- 路径红线：" + sandbox.PATH_RULE_TEXT + " 如果需求卡提到不允许的路径，就在允许路径下等价实现并在 reflection 里说明\n"
    "- 新建文件只允许 " + _PROFILE.new_file_globs[1] + " 或 " + _PROFILE.new_file_globs[0] + "（不得与内核文件同名）\n"
    "- find 必须与该文件当前内容恰好匹配一处；原样复制现有代码（含缩进与引号）\n"
    "- 必须新建 " + _PROFILE.auto_tests_dir + "/ 下的 unittest 测试覆盖验收标准；测试只用标准库与项目代码，不联网、不依赖真实 LLM\n"
    "- 代码只用标准库；禁止 subprocess/socket/网络/删除操作；禁止修改 tests/ 下既有测试、requirements、state 或内核文件\n"
    "- 改动尽量小；若出现 PREVIOUS_FAILURE，针对它修复\n"
    "- 输出必须简短完整：reflection 不超过 100 字；edits 最多 3 处最小 find/replace；" + _NEW_FILES_LIMIT + "；不要输出整文件重复代码；务必闭合 JSON\n"
    "\n- Web 任务（路径以 web/ 开头）：可改 web/src/components|lib|app 与 web/src/i18n/{zh-CN,en}.json；"
    "新增组件 web/src/components/Name.tsx、测试 web/src/components/Name.test.tsx（用 useI18n 的 t(\"key\")，测试用 @/test/render + @/test/server）；"
    "禁止新增 npm 依赖/改 web 配置/改 web/src/test|e2e/改既有 *.test.tsx/改登录与用户菜单页面；JSX 里禁止中英文字面量。\n"
    "正则约束：新代码里不能出现 subprocess、socket、eval、exec、__import__、shutil、requests、httpx、api_key、"
    "MOLT_LLM、.env、rmtree 这些字样（测试里也不要写）。"
)


def prepare_knowledge(led: Ledger, active_version: str = "") -> list[dict[str, Any]]:
    """Admitted, version-valid knowledge snippets with count/char caps (memory gate wiring)."""
    fetch_prompt = getattr(led, "recent_prompt_knowledge", None)
    fetch_any = getattr(led, "recent_knowledge", None)
    if callable(fetch_prompt):
        rows = list(fetch_prompt(KNOWLEDGE_SCAN_LIMIT))
    elif callable(fetch_any):
        rows = list(fetch_any(KNOWLEDGE_SCAN_LIMIT))
    else:
        rows = []
    gate = memory_gate.filter_injectable(rows)
    entries = planner.filter_recent_knowledge(list(gate["injectable"]), active_version)
    selected: list[dict[str, Any]] = []
    total = 0
    for entry in entries:
        text = prompt_budget.strip_code_blocks(str(entry.get("content", "")))[:KNOWLEDGE_MAX_CHARS].strip()
        if not text:
            continue
        if total + len(text) > KNOWLEDGE_TOTAL_CHARS:
            break
        selected.append({"id": entry.get("id"), "kind": entry.get("kind", ""), "text": text})
        total += len(text)
        if len(selected) >= KNOWLEDGE_MAX_ITEMS:
            break
    return selected


def _record_knowledge_links(led: Ledger, task_id: int, entries: list[dict[str, Any]]) -> None:
    """Record task -> knowledge read edges for lineage queries."""
    for entry in entries:
        knowledge_id = entry.get("id")
        if knowledge_id is None:
            continue
        try:
            record_link(led.conn, f"task:{task_id}", f"knowledge:{knowledge_id}", "used_knowledge")
        except Exception:
            continue


def _artifact_dir(settings: Settings, task_id: int) -> Path:
    path = settings.state_dir / "artifacts" / f"task-{task_id}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_artifact(settings: Settings, led: Ledger, task_id: int, name: str, text: str, kind: str) -> Path:
    path = _artifact_dir(settings, task_id) / name
    path.write_text(text, encoding="utf-8")
    led.add_artifact(task_id, kind, str(path), hashlib.sha256(text.encode("utf-8")).hexdigest(), text[:300])
    return path


def _module_outline(path: Path, max_entries: int = 80) -> str:
    """Top-level definitions of a module as `L<line> def ...` / `class ...` (cheap context)."""
    import ast

    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return ""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return ""
    entries: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = ast.unparse(node.args)
            entries.append(f"L{node.lineno} def {node.name}({args})")
        elif isinstance(node, ast.ClassDef):
            bases = ", ".join(ast.unparse(b) for b in node.bases)
            entries.append(f"L{node.lineno} class {node.name}({bases})")
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    entries.append(f"    L{sub.lineno} def {sub.name}(...)")
    if not entries:
        return "(no top-level definitions)"
    if len(entries) > max_entries:
        entries = entries[:max_entries] + [f"... ({len(entries) - max_entries} more)"]
    return "\n".join(entries)


FULL_TEXT_BUDGET_CHARS = 45_000


def _task_blob(requirement: dict[str, Any], task: dict[str, Any]) -> str:
    return " ".join(
        [
            str(requirement.get("title", "")),
            str(requirement.get("motivation", "")),
            *[str(x) for x in requirement.get("acceptance") or []],
            *[str(x) for x in requirement.get("change_points") or []],
            str(task.get("instructions", "") or ""),
        ]
    ).lower()


def relevant_editable_files(requirement: dict[str, Any], task: dict[str, Any], rels: list[str]) -> list[str]:
    """Editable files this card actually talks about (by file name), else []."""
    blob = _task_blob(requirement, task)
    hits: list[str] = []
    for rel in rels:
        name = rel.rsplit("/", 1)[-1].lower()
        if rel.lower() in blob or name in blob:
            hits.append(rel)
    return hits


def pick_full_files(requirement: dict[str, Any], task: dict[str, Any], rels: list[str], worktree: Path, hits: list[str]) -> list[str]:
    """Rank named files by mention count; keep full text within FULL_TEXT_BUDGET_CHARS (at least one)."""
    if not hits:
        return []
    blob = _task_blob(requirement, task)

    def size(rel: str) -> int:
        p = worktree / rel
        return p.stat().st_size if p.is_file() else 0

    ranked = sorted(hits, key=lambda rel: (-blob.count(rel.rsplit("/", 1)[-1].lower()), size(rel)))
    chosen: list[str] = []
    used = 0
    for rel in ranked:
        if not chosen or used + size(rel) <= FULL_TEXT_BUDGET_CHARS:
            chosen.append(rel)
            used += size(rel)
    return chosen


def build_artisan_user(repo: Path, worktree: Path, requirement: dict[str, Any], task: dict[str, Any], knowledge: list[str], failure: str) -> str:
    parts = [
        f"REQUIREMENT {requirement['req_id']}: {requirement['title']}",
        "MOTIVATION:",
        requirement.get("motivation", ""),
        "ACCEPTANCE CRITERIA:",
        "\n".join(f"- {item}" for item in requirement.get("acceptance") or []),
        "TASK INSTRUCTIONS:",
        task.get("instructions", ""),
    ]
    if knowledge:
        parts.append("LEDGER KNOWLEDGE (recent lessons):\n" + "\n".join(f"- {item}" for item in knowledge))
    rels = list(sandbox.EDITABLE_FILES)
    if not rels:
        src_root = worktree / _PROFILE.src_dir
        if src_root.is_dir():
            rels = sorted(p.relative_to(worktree).as_posix() for p in src_root.glob("*.py"))
        if not rels:
            rels = [f"{_PROFILE.src_dir}/__init__.py"]
    hits = relevant_editable_files(requirement, task, rels)
    if hits:
        picks = pick_full_files(requirement, task, rels, worktree, hits)
        dropped = [rel for rel in hits if rel not in picks]
        hits = picks
        parts.append("EDITABLE FILES: full text for the file(s) this card names; outline (L<line> def/class) for the rest.")
        if dropped:
            parts.append("OVER BUDGET (outline only): " + ", ".join(dropped))
    else:
        # No file named by the card: keep every outline and the smallest file in full as a concrete example.
        smallest = min(
            rels,
            key=lambda rel: (worktree / rel).stat().st_size if (worktree / rel).is_file() else 1 << 30,
        )
        hits = [smallest]
        parts.append("EDITABLE FILES: the card names no file; smallest file in full, outline for the rest.")
    for rel in rels:
        target = worktree / rel
        if rel in hits:
            content = target.read_text(encoding="utf-8") if target.is_file() else ""
            parts.append(f"=== {rel} (full) ===\n{content}")
        else:
            parts.append(f"=== {rel} (outline) ===\n{_module_outline(target)}")
    tests_dir = worktree / _PROFILE.auto_tests_dir
    if tests_dir.is_dir():
        names = sorted(p.name for p in tests_dir.glob("test_*.py"))
        if names:
            parts.append("EXISTING AUTO TESTS: " + ", ".join(names))
    siblings = sorted(p.name for p in (worktree / _PROFILE.src_dir).glob("*.py"))
    parts.append("ALL MODULES: " + ", ".join(siblings))
    if failure:
        parts.append("PREVIOUS_FAILURE:\n" + failure[-3000:])
    return "\n".join(parts)


def build_commit_message(requirement: dict[str, Any], task: dict[str, Any], files: list[str]) -> str:
    """Build an English, ASCII-only commit subject from ids and changed paths."""
    req_id = str(requirement.get("req_id") or "").strip()
    task_id = task.get("id", "")
    paths = [str(path).strip() for path in files if str(path).strip()]
    subject = f"artisan: {req_id} task {task_id}"
    if paths:
        subject += " - update " + ", ".join(paths)
    # Keep private/public git history English even when requirement titles are Chinese.
    return subject.encode("ascii", "ignore").decode("ascii")[:200]


def process_task(
    settings: Settings,
    repo: Path,
    led: Ledger,
    task: dict[str, Any],
    client: Any,
    log: Callable[[str], None],
) -> dict[str, Any]:
    """Implement one leased task in a worktree; leave a committed branch for Steward on success."""
    requirement = led.rows("SELECT * FROM requirements WHERE id = ?", (task["requirement_id"],))[0]
    requirement["acceptance"] = json.loads(requirement.get("acceptance_json") or "[]")
    requirement["change_points"] = json.loads(requirement.get("change_points_json") or "[]")
    base_ref = sandbox.current_branch(repo)
    branch = f"auto/task-{task['id']}"
    worktree = repo / "state" / "worktrees" / f"task-{task['id']}"
    sandbox.create_worktree(repo, branch, worktree, base_ref)
    led.update_task(task["id"], branch=branch, worktree=str(worktree))
    log(f"[artisan] task #{task['id']} ({requirement['req_id']}) worktree {worktree.name} on {base_ref}")
    sandbox.set_activity(
        led,
        "artisan",
        f"执行任务 #{task['id']}：读取需求并组装上下文",
        detail=f"{requirement['req_id']} {requirement['title'][:90]}",
        phase="preparing",
        task_id=task["id"],
        req_id=requirement["req_id"],
    )

    knowledge_entries = prepare_knowledge(led, led.get_meta("active_version", ""))
    _record_knowledge_links(led, task["id"], knowledge_entries)
    knowledge = [str(entry["text"]) for entry in knowledge_entries]
    llm_budget = daily_budget(settings.state_dir, role_cap(settings, led, "artisan"))
    feedback = ""
    success = False
    reflection = ""
    last_error = ""
    for attempt in range(1, 3):
        if tokens_exhausted(settings, led) or not llm_budget.consume():
            snapshot = llm_budget.snapshot()
            log(
                f"[artisan] task #{task['id']}: LLM budget end_reason={snapshot['end_reason']}; "
                "requeue without counting an attempt"
            )
            sandbox.remove_worktree(repo, worktree, branch)
            led.release_unattempted_lease(task["id"])
            led.update_task(task["id"], result_summary="budget_exhausted: waiting for LLM budget (resumable)")
            led.audit(
                "artisan",
                "budget_exhausted",
                f"task:{task['id']}",
                {
                    "req_id": requirement["req_id"],
                    "attempt": attempt,
                    "failure_class": "budget_exhausted",
                    "end_reason": snapshot["end_reason"],
                    "budget": snapshot,
                },
            )
            sandbox.set_activity(
                led,
                "artisan",
                f"任务 #{task['id']} 等待 LLM 预算恢复",
                detail=f"{requirement['req_id']} · 未计尝试次数，已放回队列",
                phase="waiting",
                task_id=task["id"],
                req_id=requirement["req_id"],
            )
            return {"status": "budget_exhausted", "task_id": task["id"]}
        sandbox.set_activity(
            led,
            "artisan",
            f"任务 #{task['id']} 第 {attempt} 次尝试：调用 LLM 生成代码改动",
            detail=f"{requirement['req_id']} {requirement['title'][:90]}",
            phase="llm",
            task_id=task["id"],
            req_id=requirement["req_id"],
        )
        try:
            if hasattr(client, "bind"):
                client.bind(task_id=task["id"])
            user = build_artisan_user(repo, worktree, requirement, task, knowledge, feedback)
            raw = client.complete_json(
                ARTISAN_SYSTEM, user, temperature=0.2, max_tokens=8000, reasoning_effort="low",
                purpose="candidate_diff",
            )
        except Exception as exc:
            last_error = f"model call failed: {type(exc).__name__}: {exc}"
            feedback = "上一次模型输出无效或被截断，请重新给出更短且完整合法的 JSON：\n" + last_error
            log(f"[artisan] attempt {attempt}: {last_error[:160]}")
            continue
        reflection = str(raw.get("reflection", ""))[:300] if isinstance(raw, dict) else ""
        sandbox.set_activity(
            led,
            "artisan",
            f"任务 #{task['id']} 第 {attempt} 次尝试：应用改动并跑测试",
            detail=f"{requirement['req_id']} · {reflection[:80]}",
            phase="testing",
            task_id=task["id"],
            req_id=requirement["req_id"],
        )
        try:
            diff_info = sandbox.apply_candidate(worktree, raw)
        except sandbox.RuleError as exc:
            last_error = str(exc)
            feedback = f"候选改动被规则拒绝: {exc}"
            sandbox.git(worktree, "reset", "--hard", base_ref)
            sandbox.git(worktree, "clean", "-fd")
            log(f"[artisan] attempt {attempt}: rules rejected: {exc}")
            sandbox.set_activity(
                led,
                "artisan",
                f"任务 #{task['id']} 改动被规则拒绝，准备重试",
                detail=str(exc)[:120],
                phase="retrying",
                task_id=task["id"],
                req_id=requirement["req_id"],
            )
            continue
        log(f"[artisan] attempt {attempt}: edits applied {diff_info['files']} (+{diff_info['added']}/-{diff_info['deleted']})")
        checks = sandbox.run_checks(worktree)
        if not checks["ok"]:
            last_error = checks["output"][-800:]
            feedback = "自测失败（需要让 tests 全部通过）:\n" + checks["output"][-1500:]
            sandbox.git(worktree, "reset", "--hard", base_ref)
            sandbox.git(worktree, "clean", "-fd")
            log(f"[artisan] attempt {attempt}: checks failed ({checks.get('step')})")
            sandbox.set_activity(
                led,
                "artisan",
                f"任务 #{task['id']} 自测未通过，回滚并准备重试",
                detail=f"{requirement['req_id']} · {checks.get('step') or 'tests'}",
                phase="retrying",
                task_id=task["id"],
                req_id=requirement["req_id"],
            )
            continue
        sandbox.set_activity(
            led,
            "artisan",
            f"任务 #{task['id']} 测试通过，提交分支",
            detail=f"{requirement['req_id']} · {', '.join(diff_info['files'])}",
            phase="committing",
            task_id=task["id"],
            req_id=requirement["req_id"],
        )
        sandbox.git_ok(worktree, "add", "-A")
        sandbox.git_ok(
            worktree,
            "commit",
            "-m",
            build_commit_message(requirement, task, list(diff_info["files"])),
        )
        success = True
        break

    if success:
        diff_path = _write_artifact(settings, led, task["id"], "diff.patch", sandbox.git(worktree, "show", "HEAD").stdout, "diff")
        _write_artifact(settings, led, task["id"], "tests.log", checks["output"], "tests")
        led.update_task(
            task["id"],
            status="done",
            result_summary=(reflection or "changes applied")[:500],
            artifact_path=str(_artifact_dir(settings, task["id"])),
        )
        led.audit("artisan", "task_done", f"task:{task['id']}", {"req_id": requirement["req_id"], "files": diff_info["files"], "diff": diff_path.name})
        log(f"[artisan] task #{task['id']} done -> waiting for Steward")
        sandbox.set_activity(
            led,
            "artisan",
            f"任务 #{task['id']} 已完成并提交，等待任务管理者验收",
            detail=f"{requirement['req_id']} {requirement['title'][:90]}",
            phase="submitted",
            task_id=task["id"],
            req_id=requirement["req_id"],
        )
        return {"status": "done", "task_id": task["id"], "files": diff_info["files"]}
    # failed: clean up worktree/branch
    sandbox.remove_worktree(repo, worktree, branch)
    failure_reason = last_error or feedback or "unknown failure"
    failure_class = failure_taxonomy.classify(failure_reason)
    _write_artifact(settings, led, task["id"], "failure.txt", failure_reason, "failure")
    led.update_task(
        task["id"],
        status="failed",
        failure_class=failure_class,
        result_summary=failure_reason[:500],
        worktree="",
        branch="",
    )
    led.audit(
        "artisan",
        "task_failed",
        f"task:{task['id']}",
        {
            "req_id": requirement["req_id"],
            "error": failure_reason[:300],
            "failure_class": failure_class,
        },
    )
    log(f"[artisan] task #{task['id']} failed: {(last_error or feedback)[:200]}")
    sandbox.set_activity(
        led,
        "artisan",
        f"任务 #{task['id']} 失败，等待下一个任务",
        detail=(last_error or feedback)[:160],
        phase="idle",
        task_id=task["id"],
        req_id=requirement["req_id"],
    )
    return {"status": "failed", "task_id": task["id"], "error": last_error or feedback}


def run_once(
    settings: Settings,
    repo: Path,
    led: Ledger,
    client: Any,
    log: Callable[[str], None],
    worker_name: str = "artisan-1",
) -> dict[str, Any] | None:
    task = led.claim_next_queued_task(worker_name, lease_seconds=900)
    if task is None:
        return None
    return process_task(settings, repo, led, task, client, log)


def artisan_forever(
    settings: Settings,
    repo: Path | None = None,
    *,
    client: Any | None = None,
    log: Callable[[str], None] | None = None,
    idle_seconds: float = 2.0,
) -> None:
    log = log or (lambda message: print(message, flush=True))
    repo = repo or settings.repo_root
    if client is None:
        from .llm import LLMClient, ledger_trace_sink

        client = LLMClient(settings, role="artisan", trace=ledger_trace_sink(settings.ledger_path))
    led = Ledger(settings.ledger_path)
    sandbox.start_heartbeat_thread(settings.ledger_path, "artisan")
    worker_name = f"artisan-{__import__('os').getpid()}"
    log(f"[artisan] started pid={__import__('os').getpid()} repo={repo}")
    try:
        while True:
            sandbox.write_heartbeat(led, "artisan")
            if not runtime_settings.get_bool(led, "artisan.enabled", True):
                sandbox.set_activity(
                    led,
                    "artisan",
                    "系统设置已暂停工匠执行（Artisan 暂停）",
                    detail="队列中的任务保持排队，开启后继续领取",
                    phase="paused",
                )
                time.sleep(idle_seconds)
                continue
            try:
                result = run_once(settings, repo, led, client, log, worker_name=worker_name)
            except Exception as exc:
                log(f"[artisan] error: {type(exc).__name__}: {exc}")
                result = None
            if result is None:
                sandbox.set_activity(led, "artisan", "空闲：等待任务管理者派发任务", phase="idle")
            time.sleep(idle_seconds)
    finally:
        led.close()
