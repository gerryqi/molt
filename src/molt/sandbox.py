"""Kernel helpers shared by Steward / Artisan / Anchor: git worktrees, diff rules, checks, versions.

This module is frozen (evolving code cannot edit it).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from . import workspace
from .ledger import Ledger, utcnow

# Sandbox policy comes from the active WorkspaceProfile (process = one workspace;
# MOLT_WORKSPACE selects a nova profile, default is Molt self — values identical
# to the historical hard-coded literals).
PROFILE = workspace.current()
FROZEN_FILES = PROFILE.frozen
EDITABLE_FILES = PROFILE.editable
NEW_FILE_PATTERNS = PROFILE.compiled_new_file()
PATH_RULE_TEXT = PROFILE.path_rule_text()
MAX_FILES = 5
MAX_LINES = 260
FORBIDDEN_PATTERNS = (
    r"\bsubprocess\b",
    r"os\.system",
    r"\beval\(",
    r"\bexec\(",
    r"__import__",
    r"\bsocket\b",
    r"\brequests\b",
    r"http\.client",
    r"\bhttpx\b",
    r"\bshutil\b",
    r"rmtree",
    r"\.env\b",
    r"api_key",
    r"MOLT_LLM",
    r"ledger\.py",
)


class RuleError(ValueError):
    """Candidate change broke a machine-checkable rule."""


def git(cwd: str | Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )


def git_ok(cwd: str | Path, *args: str) -> str:
    res = git(cwd, *args)
    if res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {res.stderr.strip() or res.stdout.strip()}")
    return res.stdout.strip()


def current_branch(repo: Path) -> str:
    return git_ok(repo, "symbolic-ref", "--short", "HEAD")


def create_worktree(repo: Path, branch: str, worktree: Path, base_ref: str) -> None:
    remove_worktree(repo, worktree, branch)
    worktree.parent.mkdir(parents=True, exist_ok=True)
    git_ok(repo, "worktree", "add", "-b", branch, str(worktree), base_ref)


def remove_worktree(repo: Path, worktree: Path, branch: str = "") -> None:
    if worktree.exists():
        git(repo, "worktree", "remove", "--force", str(worktree))
        if worktree.exists():
            shutil.rmtree(worktree, ignore_errors=True)
    git(repo, "worktree", "prune")
    if branch and branch in git(repo, "branch", "--list", branch).stdout:
        git(repo, "branch", "-D", branch)


# --- applying candidate edits with rules --------------------------------------


_FROZEN_LOWER = frozenset(p.lower() for p in FROZEN_FILES)


def _norm_lower(path: str) -> str:
    return str(path or "").replace("\\", "/").strip().lower()


def is_frozen_path(path: str) -> bool:
    """Case-insensitive frozen-file check (NTFS / macOS resolve paths case-insensitively)."""
    return _norm_lower(path) in _FROZEN_LOWER


def is_protected_path(path: str) -> bool:
    """Case-insensitive protected-prefix check."""
    low = _norm_lower(path)
    return any(low.startswith(str(prefix).lower()) for prefix in (PROFILE.protected_prefixes or ()))


def is_readonly_path(path: str) -> bool:
    """Case-insensitive read-only pattern check (existing *.test.* / *.spec.* files)."""
    low = _norm_lower(path)
    return any(p.search(low) for p in PROFILE.compiled_readonly())


def _check_path(path: str, is_new: bool) -> None:
    if not path or path.startswith("/") or ".." in Path(path).parts or "\\" in path:
        raise RuleError(f"invalid path: {path!r}")
    if any(part != part.rstrip(" .") for part in Path(path).parts):
        raise RuleError(f"invalid path (trailing dot or space): {path!r}")
    auto_ok = bool(PROFILE.auto_exception) and path.startswith(PROFILE.auto_exception)
    if is_frozen_path(path) or is_protected_path(path):
        if not auto_ok:
            raise RuleError(f"path is frozen: {path}")
    if not is_new and is_readonly_path(path):
        raise RuleError(f"path is read-only: {path}")
    if is_new:
        if not any(pattern.match(path) for pattern in NEW_FILE_PATTERNS):
            raise RuleError(f"new file path not allowed: {path}")
        if is_frozen_path(path):
            raise RuleError(f"path is frozen: {path}")
    elif path not in EDITABLE_FILES and not auto_ok:
        pattern_ok = any(pattern.match(path) for pattern in NEW_FILE_PATTERNS)
        low = _norm_lower(path)
        prefix_ok = any(low.startswith(str(prefix).lower()) for prefix in PROFILE.editable_prefixes)
        if not (PROFILE.mode != "self" and pattern_ok) and not prefix_ok:
            raise RuleError(f"path is not editable: {path}")
    lowered = path.lower()
    for pattern in FORBIDDEN_PATTERNS:
        if re.search(pattern, lowered):
            raise RuleError(f"forbidden reference in path: {path}")


def _scan_added(text: str) -> str | None:
    lowered = text.lower()
    for pattern in FORBIDDEN_PATTERNS:
        if re.search(pattern, lowered):
            return f"forbidden content in candidate diff: {pattern}"
    return None


def _rollback(worktree: Path) -> None:
    git(worktree, "reset", "-q")
    git(worktree, "checkout", "--", ".")
    git(worktree, "clean", "-fd")


def apply_candidate(worktree: Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Apply {"edits": [...], "new_files": {...}} inside the worktree and enforce diff rules."""
    try:
        return _apply_candidate_inner(worktree, payload)
    except RuleError:
        _rollback(worktree)
        raise


def _apply_candidate_inner(worktree: Path, payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise RuleError("candidate payload must be a JSON object")
    edits = payload.get("edits") or []
    new_files = payload.get("new_files") or {}
    if not isinstance(edits, list) or not isinstance(new_files, dict):
        raise RuleError("payload must have 'edits' (list) and 'new_files' (object)")
    if not edits and not new_files:
        raise RuleError("candidate produced no changes")

    for edit in edits:
        if not isinstance(edit, dict):
            raise RuleError("edit must be an object")
        path = str(edit.get("path", "")).strip()
        _check_path(path, is_new=False)
        find = edit.get("find")
        replace = edit.get("replace")
        if not isinstance(find, str) or not find:
            raise RuleError("edit missing non-empty 'find'")
        if not isinstance(replace, str):
            raise RuleError("edit missing 'replace'")
        if find == replace:
            raise RuleError("edit does not change content")
        target = worktree / path
        if not target.is_file():
            raise RuleError(f"file not found: {path}")
        text = target.read_text(encoding="utf-8")
        count = text.count(find)
        if count == 0:
            raise RuleError(f"find text not found in {path}")
        if count > 1:
            raise RuleError(f"find text matched {count} times in {path}; include more context")
        target.write_text(text.replace(find, replace, 1), encoding="utf-8")

    for path, content in new_files.items():
        path = str(path).strip()
        _check_path(path, is_new=True)
        if not isinstance(content, str) or not content.strip():
            raise RuleError(f"new file {path} has no content")
        target = worktree / path
        if target.exists():
            raise RuleError(f"new file already exists: {path}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    # diff rules on tracked + new files
    stat = git(worktree, "add", "-A")
    if stat.returncode != 0:
        raise RuleError(f"git add failed: {stat.stderr.strip()}")
    numstat = git(worktree, "diff", "--cached", "--numstat").stdout.splitlines()
    files: list[str] = []
    added = deleted = 0
    for line in numstat:
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        add_s, del_s, path = parts
        files.append(path)
        added += int(add_s) if add_s.isdigit() else 0
        deleted += int(del_s) if del_s.isdigit() else 0
    if not files:
        raise RuleError("candidate produced no diff")
    if len(files) > MAX_FILES:
        raise RuleError(f"too many files changed: {len(files)} > {MAX_FILES}")
    if added + deleted > MAX_LINES:
        raise RuleError(f"change too large: {added + deleted} lines > {MAX_LINES}")
    cached_diff = git(worktree, "diff", "--cached").stdout
    forbidden = _scan_added(cached_diff)
    if forbidden:
        raise RuleError(forbidden)
    return {"files": files, "added": added, "deleted": deleted, "diff": cached_diff}


def run_checks(worktree: Path, timeout: int = 240) -> dict[str, Any]:
    """Run compile + full unittest suite inside the worktree."""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(worktree / "src")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    outputs = []
    test_dirs = [PROFILE.tests_dir]
    if PROFILE.auto_tests_dir != PROFILE.tests_dir:
        test_dirs.append(PROFILE.auto_tests_dir)
    steps: list[tuple[str, list[str]]] = [
        ("compile", [sys.executable, "-m", "compileall", "-q", str(worktree / "src")]),
    ]
    for idx, tdir in enumerate(test_dirs):
        label = PROFILE.tests_dir if idx == 0 else "tests_auto"
        if (worktree / tdir).is_dir():
            steps.append((label, [sys.executable, "-m", "unittest", "discover", "-s", tdir]))
    for label, cmd in steps:
        try:
            proc = subprocess.run(
                cmd, cwd=str(worktree), env=env, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "output": f"{label}: timeout after {timeout}s", "step": label}
        out = (proc.stdout or "") + (proc.stderr or "")
        outputs.append(f"--- {label} ---\n{out[-2500:]}")
        if proc.returncode != 0:
            return {"ok": False, "output": "\n".join(outputs)[-4000:], "step": label}
    return {"ok": True, "output": "\n".join(outputs)[-4000:], "step": "ok"}


# --- versions / deployment pointers -------------------------------------------


def versions_root(repo: Path) -> Path:
    return repo / "state" / "versions"


def snapshot_src(repo: Path, tag: str) -> Path:
    """Copy src/ into state/versions/<tag>/src for running a versioned copy of the system."""
    target = versions_root(repo) / tag / "src"
    if target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        repo / "src",
        target,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    return target


def version_src(repo: Path, version: str) -> Path:
    return versions_root(repo) / version / "src"


# --- activity (what each role is doing right now) ------------------------------


def set_activity(
    led: Ledger,
    role: str,
    doing: str,
    *,
    detail: str = "",
    phase: str = "",
    task_id: int | None = None,
    req_id: str = "",
    workspace_id: str | None = None,
) -> None:
    payload = {
        "doing": doing[:160],
        "detail": detail[:300],
        "phase": phase,
        "task_id": task_id,
        "req_id": req_id,
        "since": utcnow(),
        "ts": time.time(),
    }
    try:
        led.set_meta(activity_key(role, workspace_id), json.dumps(payload, ensure_ascii=False))
    except Exception:
        pass


def activity_key(role: str, workspace_id: str | None = None) -> str:
    """Self keeps the historical key; nova instances namespace their activity."""
    wid = workspace_id or workspace.current_id()
    return f"{role}_activity" if wid == "self" else f"{role}_activity.{wid}"


def read_activity(led: Ledger, role: str, workspace_id: str | None = None) -> dict[str, Any] | None:
    raw = led.get_meta(activity_key(role, workspace_id), "")
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except Exception:
        return None
    try:
        data["age"] = round(time.time() - float(data.get("ts") or 0), 1)
    except Exception:
        data["age"] = None
    data["at"] = time.strftime("%H:%M:%S", time.localtime(float(data.get("ts") or 0)))
    return data


# --- heartbeats ---------------------------------------------------------------


def heartbeat_key(role: str, workspace_id: str | None = None) -> str:
    """Self keeps the historical key; nova instances namespace their heartbeats.

    Default workspace is read from MOLT_WORKSPACE at call time rather than the
    import-time profile snapshot so a late env switch can never write the host key.
    """
    wid = workspace_id or workspace.current_id()
    return f"{role}_heartbeat" if wid == "self" else f"{role}_heartbeat.{wid}"


def write_heartbeat(led: Ledger, role: str, pid: int | None = None) -> None:
    led.set_meta(heartbeat_key(role), f"{pid if pid is not None else os.getpid()}|{utcnow()}")


def start_heartbeat_thread(ledger_path: str, role: str, interval: float = 5.0) -> None:
    """Keep the role heartbeat fresh even while a long LLM call is blocking the main loop."""
    import threading

    pid = os.getpid()

    def loop() -> None:
        try:
            led = Ledger(ledger_path)
        except Exception:
            return
        try:
            while True:
                write_heartbeat(led, role, pid=pid)
                time.sleep(interval)
        except Exception:
            pass
        finally:
            try:
                led.close()
            except Exception:
                pass

    threading.Thread(target=loop, daemon=True, name=f"hb-{role}").start()


def read_heartbeat(
    led: Ledger, role: str, workspace_id: str | None = None
) -> tuple[int, float] | None:
    raw = led.get_meta(heartbeat_key(role, workspace_id), "")
    if not raw or "|" not in raw:
        return None
    pid_s, ts_s = raw.split("|", 1)
    try:
        from datetime import datetime

        ts = datetime.fromisoformat(ts_s).timestamp()
    except Exception:
        return None
    try:
        return int(pid_s), ts
    except ValueError:
        return None


def heartbeat_fresh(led: Ledger, role: str, max_age: float = 90.0) -> bool:
    beat = read_heartbeat(led, role)
    if not beat:
        return False
    return (time.time() - beat[1]) <= max_age
