"""Behavior proof gate (F-020): a test the candidate added must fail before the change and pass after it.

The existing gates prove "nothing got worse" (regression guard, hidden audit) or "the quotes match the
artifacts" (verdict evidence).  None of them proves the change itself does anything.  This gate closes
that hole deterministically: every test file the candidate *added* under the profile's auto-test
directory is re-run twice --

    base (detached worktree at merge-base)  -> must NOT pass (fail, error or import error)
    head (candidate worktree)               -> must pass, and must really run at least one test

A test that already passes on the base commit is not evidence for the change, so the gate rejects the
candidate.  Only the added test file itself is copied into the base tree (helpers it imports from the
candidate are absent there, which is fine: a missing dependency also counts as "did not pass").
Git / environment problems degrade to ``skipped``: the gate can only ever tighten, never block a
merge because of a broken checkout.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

MAX_FILES = 4
TEST_TIMEOUT = 120
GIT_TIMEOUT = 120
TIMEOUT_MARKER = "timeout after "
_RAN_RE = re.compile(r"^Ran (\d+) tests? in ", re.M)


def added_test_files(name_status: str, prefix: str = "tests/auto") -> list[str]:
    """Added direct children ``<prefix>/test_*.py`` from ``git diff --name-status`` (capped at MAX_FILES).

    Nested paths (``<prefix>/sub/test_x.py``) are ignored: the base run copies the file alone, so a
    nested test would not resolve its package.
    """
    pref = str(prefix or "").strip("/").replace("\\", "/")
    out: list[str] = []
    for line in str(name_status or "").splitlines():
        parts = line.split("\t")
        if len(parts) != 2:
            continue
        status, path = parts[0].strip(), parts[1].strip().replace("\\", "/")
        if not status.startswith("A") or not path.startswith(pref + "/"):
            continue
        rest = path[len(pref) + 1:]
        if not rest or "/" in rest:
            continue  # only direct children of the auto-test directory
        name = rest
        if not (name.startswith("test_") and name.endswith(".py")):
            continue
        if path not in out:
            out.append(path)
    return out[:MAX_FILES]


def ran_tests(output: str) -> int:
    """Number of tests unittest reported as run (0 when the output has no ``Ran N tests`` line)."""
    match = _RAN_RE.search(output or "")
    return int(match.group(1)) if match else 0


def run_test_file(worktree: Path, rel_path: str, timeout: int = TEST_TIMEOUT) -> tuple[bool, str]:
    """Run one test file inside a worktree; returns (passed, output tail).

    "Passed" means: exit code 0, a clean ``OK`` run and at least one test actually executed.  A file
    with no test case (or a timeout) does not count as passing.
    """
    root = Path(worktree)
    if not rel_path or rel_path.startswith("/") or ".." in Path(rel_path).parts:
        return False, f"invalid test path: {rel_path!r}"
    if not (root / rel_path).is_file():
        return False, f"test file not found: {rel_path}"
    env = dict(os.environ)
    env["PYTHONPATH"] = str(root / "src")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    start_dir = str(Path(rel_path).parent).replace("\\", "/")
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", start_dir, "-p", Path(rel_path).name],
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return False, f"{TIMEOUT_MARKER}{timeout}s: {rel_path}"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"
    output = (proc.stdout or "") + (proc.stderr or "")
    passed = proc.returncode == 0 and ran_tests(output) > 0
    return passed, output[-1500:]


def summarize(head: dict[str, bool], base: dict[str, bool], files: list[str]) -> dict[str, Any]:
    """Gate decision: head must pass (and really run tests), base must not pass."""
    broken = [f for f in files if not head.get(f)]
    weak = [f for f in files if head.get(f) and base.get(f) is True]
    reason = ""
    if not files:
        reason = "no proof test files"
    elif broken:
        reason = f"proof test does not pass on head: {', '.join(broken)}"
    elif weak:
        reason = f"proof test already passes on base: {', '.join(weak)}"
    return {"ok": not reason, "reason": reason, "weak": weak, "broken": broken}


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), "-c", "core.quotepath=false", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=GIT_TIMEOUT,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git {args[0]} failed: {(proc.stderr or proc.stdout).strip()[:200]}")
    return proc.stdout or ""


def _remove_worktree(repo: Path, base_tree: Path) -> None:
    """Force-remove a temporary worktree (git first, then rm -rf, then prune so later runs are clean)."""
    try:
        if base_tree.exists():
            _git(repo, "worktree", "remove", "--force", str(base_tree))
    except Exception:
        pass
    if base_tree.exists():
        shutil.rmtree(base_tree, ignore_errors=True)
    try:
        _git(repo, "worktree", "prune")
    except Exception:
        pass


def evaluate(repo: Path, worktree: Path, base_sha: str, files: list[str], timeout: int = TEST_TIMEOUT) -> dict[str, Any]:
    """Run the added tests on head and on a detached worktree at ``base_sha`` (never raises)."""
    head: dict[str, bool] = {}
    base: dict[str, bool] = {}
    head_timeout: list[str] = []
    base_timeout: list[str] = []
    for rel in files:
        head[rel], out = run_test_file(worktree, rel, timeout)
        if out.startswith(TIMEOUT_MARKER):
            head_timeout.append(rel)
    base_tree = Path(worktree).parent / f"proof-base-{Path(worktree).name}"
    try:
        _remove_worktree(repo, base_tree)
        _git(repo, "worktree", "add", "--detach", str(base_tree), base_sha)
        for rel in files:
            src = Path(worktree) / rel
            if not src.is_file():
                continue
            dst = base_tree / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(src.read_bytes())  # byte copy: CRLF / encoding must not distort the probe
            base[rel], out = run_test_file(base_tree, rel, timeout)
            if out.startswith(TIMEOUT_MARKER):
                base_timeout.append(rel)
    except Exception as exc:
        summary = summarize(head, base, files)
        summary.update({"files": files, "head": head, "base": base, "skipped": ""})
        if summary["broken"]:
            return summary
        return {
            "files": files,
            "head": head,
            "base": base,
            "ok": True,
            "reason": "",
            "skipped": f"{type(exc).__name__}: {exc}",
        }
    finally:
        _remove_worktree(repo, base_tree)
    if base_timeout:
        return {
            "files": files,
            "head": head,
            "base": base,
            "ok": True,
            "reason": "",
            "skipped": f"{TIMEOUT_MARKER}{timeout}s on base: {', '.join(base_timeout)}",
        }
    summary = summarize(head, base, files)
    if head_timeout and summary["broken"]:
        summary["reason"] = f"{summary['reason']} ({TIMEOUT_MARKER}{timeout}s)"
    summary.update({"files": files, "head": head, "base": base, "skipped": ""})
    return summary


def check(
    led: Any, repo: Path, task: dict[str, Any], branch: str, worktree: Path, *, log: Any = None
) -> dict[str, Any] | None:
    """Run the proof gate for one candidate; returns the report, or None when the gate does not apply."""
    from . import runtime_settings, sandbox, workspace as _workspace

    if not runtime_settings.get_bool(led, "steward.proof_gate", True):
        return None
    try:
        merged = sandbox.git(repo, "merge-base", "HEAD", branch)
        base = (merged.stdout or "").strip() if merged.returncode == 0 else ""
    except Exception:
        base = ""
    if not base:
        return None
    profile = _workspace.current()
    try:
        diff = sandbox.git(
            repo, "-c", "core.quotepath=false", "diff", "--name-status", base, branch, "--", profile.auto_tests_dir
        )
        status = (diff.stdout or "") if diff.returncode == 0 else ""
    except Exception:
        status = ""
    files = added_test_files(status, prefix=profile.auto_tests_dir)
    if not files:
        return None
    report = evaluate(repo, worktree, base, files)
    led.audit(
        "steward",
        "proof_gate",
        f"task:{task.get('id')}",
        {
            "ok": bool(report.get("ok")),
            "reason": str(report.get("reason", ""))[:200],
            "skipped": str(report.get("skipped", ""))[:200],
            "files": files,
            "head": report.get("head", {}),
            "base": report.get("base", {}),
        },
    )
    if log is not None and not report.get("skipped") and not report.get("ok"):
        log(f"[steward] proof gate rejected task #{task.get('id')}: {str(report.get('reason', ''))[:200]}")
    return report
