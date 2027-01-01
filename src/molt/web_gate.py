"""Web console gate (F-023): deterministic static checks plus optional node checks for web/ diffs.

The console is a Next.js static export under web/.  The self-evolution loop may now edit UI code, so a
candidate that touches web/ must prove:

* static (always, stdlib only): both i18n dictionaries stay key-aligned and every literal ``t("k")``
  resolves; no CJK copy is added to .ts/.tsx (copy belongs in the dictionaries); new vitest files
  carry an import and an ``expect(``;
* node (only when web/node_modules and npm exist): eslint, tsc --noEmit, vitest, next build and the
  180 KB first-load budget on the built export; new web test files must also fail on the base commit;
* when node_modules is missing the node part is reported as ``skipped`` and never blocks the merge.

``check`` returns a JSON-serialisable report; the caller (steward) rejects on ``ok = False`` and
publishes ``built_out`` into ``web/out`` after a successful merge.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import runtime_settings, sandbox

CJK_RE = re.compile(r"[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]")
T_CALL_RE = re.compile(r"""\bt\(\s*["']([A-Za-z0-9_.-]+)["']""")
I18N_FILES = ("web/src/i18n/zh-CN.json", "web/src/i18n/en.json")
MAX_ADDED_TESTS = 8  # a 5-file candidate budget can add at most 5 test files
TIMEOUT_LINT = 180
TIMEOUT_TYPECHECK = 180
TIMEOUT_VITEST = 240
TIMEOUT_BUILD = 420
TIMEOUT_BUNDLE = 120
GIT_TIMEOUT = 120


def touched_web_files(diff_text: str) -> list[str]:
    """Paths under web/ touched by a unified diff (``+++`` headers, deduped, in order)."""
    out: list[str] = []
    for line in str(diff_text or "").splitlines():
        if not line.startswith("+++ "):
            continue
        path = line[4:].strip().split("\t")[0]
        if path.startswith(("a/", "b/")):
            path = path[2:]
        if not path or path == "/dev/null":
            continue
        if path.startswith("web/") and path not in out:
            out.append(path)
    return out


def cjk_violations(diff_text: str) -> list[str]:
    """Added lines in web/src code must hold no CJK copy (all copy goes through the dictionaries)."""
    violations: list[str] = []
    current = ""
    for line in str(diff_text or "").splitlines():
        if line.startswith("+++ "):
            current = line[4:].strip().split("\t")[0]
            if current.startswith(("a/", "b/")):
                current = current[2:]
            continue
        if not line.startswith("+") or line.startswith("+++"):
            continue
        if not current.startswith("web/src/") or current in I18N_FILES:
            continue
        if current.endswith((".test.tsx", ".test.ts", ".spec.tsx", ".spec.ts")):
            continue
        if current.endswith((".ts", ".tsx")) and CJK_RE.search(line[1:]):
            violations.append(f"{current}: {line[1:].strip()[:80]}")
    return violations[:10]


def added_web_test_files(name_status: str) -> list[str]:
    """Added ``web/src/**/*.test.ts(x)`` paths from ``git diff --name-status`` output."""
    out: list[str] = []
    for line in str(name_status or "").splitlines():
        parts = line.split("\t")
        if len(parts) != 2 or not parts[0].strip().startswith("A"):
            continue
        path = parts[1].strip().replace("\\", "/")
        if path.startswith("web/src/") and path.endswith((".test.tsx", ".test.ts")):
            if path not in out:
                out.append(path)
    return out[:MAX_ADDED_TESTS]


def i18n_problems(worktree: Path) -> list[str]:
    """Both dictionaries parse, share one key set, and every literal t("k") in web/src exists."""
    root = Path(worktree)
    problems: list[str] = []
    keys: dict[str, set[str]] = {}
    for rel in I18N_FILES:
        try:
            data = json.loads((root / rel).read_text(encoding="utf-8"))
        except Exception as exc:
            problems.append(f"{rel}: unreadable ({type(exc).__name__})")
            continue
        if not isinstance(data, dict):
            problems.append(f"{rel}: top level must be an object")
            continue
        keys[rel] = {str(k) for k in data}
    zh, en = keys.get(I18N_FILES[0]), keys.get(I18N_FILES[1])
    if zh is not None and en is not None and zh != en:
        problems.append(f"i18n key mismatch: only_zh={sorted(zh - en)[:5]} only_en={sorted(en - zh)[:5]}")
    if zh is not None:
        src = root / "web" / "src"
        for path in sorted(src.rglob("*.ts*")) if src.is_dir() else []:
            if path.name.endswith((".test.ts", ".test.tsx")):
                continue
            if path.parent.name == "i18n" and path.name == "index.tsx":
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            for key in T_CALL_RE.findall(text):
                if key not in zh:
                    problems.append(f"{path.relative_to(root).as_posix()}: unknown i18n key {key}")
    return problems[:10]


def added_web_test_problems(worktree: Path, added_test_files: list[str]) -> list[str]:
    """New vitest files must import the module under test and assert with ``expect(``."""
    problems: list[str] = []
    for rel in added_test_files or []:
        try:
            text = (Path(worktree) / rel).read_text(encoding="utf-8")
        except Exception:
            problems.append(f"{rel}: unreadable")
            continue
        if "expect(" not in text:
            problems.append(f"{rel}: no expect() assertion")
        if not re.search(r"^\s*import\s", text, re.M):
            problems.append(f"{rel}: no import of the module under test")
    return problems


def node_available(repo: Path) -> tuple[bool, str]:
    """(True, '') when the console toolchain can run: npm on PATH and web/node_modules present."""
    if shutil.which("npm") is None:
        return False, "npm not on PATH"
    if not (Path(repo) / "web" / "node_modules").is_dir():
        return False, "web/node_modules missing (run npm ci in web/)"
    return True, ""


def link_node_modules(worktree: Path, repo: Path) -> Path | None:
    """Expose the shared install inside the candidate worktree (junction / symlink, never a copy)."""
    target = Path(repo) / "web" / "node_modules"
    link = Path(worktree) / "web" / "node_modules"
    if link.exists() or link.is_symlink():
        return link
    if not (Path(worktree) / "web").is_dir():
        return None
    if os.name == "nt":
        proc = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True)
        if proc.returncode != 0:
            return None
    else:
        try:
            os.symlink(target, link, target_is_directory=True)
        except OSError:
            return None
    return link


def _run(name: str, cmd: list[str], cwd: Path, timeout: int) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            shell=(os.name == "nt"),
        )
    except Exception as exc:
        return False, f"{name}: {type(exc).__name__}: {exc}"
    return proc.returncode == 0, (((proc.stdout or "") + (proc.stderr or ""))[-1200:])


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


def node_checks(worktree: Path, repo: Path, *, build: bool = True, test_files: list[str] | None = None) -> dict[str, Any]:
    """lint -> typecheck -> vitest -> (build -> bundle budget) inside the candidate worktree."""
    if link_node_modules(worktree, repo) is None:
        return {"ran": False, "skipped": "node_modules link failed", "ok": True, "results": {}, "built_out": ""}
    web = Path(worktree) / "web"
    vitest_cmd = ["npx", "vitest", "run", *[rel[len("web/"):] for rel in (test_files or [])]]
    steps: list[tuple[str, list[str], int]] = [
        ("lint", ["npm", "run", "lint"], TIMEOUT_LINT),
        ("typecheck", ["npm", "run", "typecheck"], TIMEOUT_TYPECHECK),
        ("vitest", vitest_cmd, TIMEOUT_VITEST),
    ]
    if build:
        steps.append(("build", ["npm", "run", "build"], TIMEOUT_BUILD))
    results: dict[str, dict[str, Any]] = {}
    ok = True
    for name, cmd, timeout in steps:
        passed, out = _run(name, cmd, web, timeout)
        results[name] = {"ok": passed, "output": out}
        if not passed:
            ok = False
            break
    built_out = ""
    if ok and build:
        passed, out = _run(
            "bundle", [sys.executable, str(Path(worktree) / "scripts" / "check_bundle.py")], worktree, TIMEOUT_BUNDLE
        )
        results["bundle"] = {"ok": passed, "output": out}
        ok = ok and passed
        target = web / "out"
        if ok and target.is_dir():
            built_out = str(target)
    return {"ran": True, "skipped": "", "ok": ok, "results": results, "built_out": built_out}


def base_fail_check(repo: Path, worktree: Path, base_sha: str, test_files: list[str]) -> dict[str, Any]:
    """A new web test must pass on head and NOT pass on the base commit (nothing to prove otherwise)."""
    if not test_files:
        return {"ok": True, "skipped": "no new web test files"}
    base_tree = Path(worktree).parent / f"webbase-{Path(worktree).name}"
    try:
        if base_tree.exists():
            _git(repo, "worktree", "remove", "--force", str(base_tree))
        _git(repo, "worktree", "add", "--detach", str(base_tree), base_sha)
        if link_node_modules(base_tree, repo) is None:
            return {"ok": True, "skipped": "node_modules link failed"}
        for rel in test_files:
            src = Path(worktree) / rel
            dst = base_tree / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(src.read_bytes())
        passed, out = _run(
            "vitest-base",
            ["npx", "vitest", "run", *[rel[len("web/"):] for rel in test_files]],
            base_tree / "web",
            TIMEOUT_VITEST,
        )
        return {"ok": not passed, "base_passed": passed, "output": out}
    except Exception as exc:
        return {"ok": True, "skipped": f"{type(exc).__name__}: {exc}"}
    finally:
        link = base_tree / "web" / "node_modules"
        try:
            if link.is_symlink():
                os.unlink(link)
            elif link.exists() and os.name == "nt":
                subprocess.run(["cmd", "/c", "rmdir", str(link)], capture_output=True, text=True, timeout=GIT_TIMEOUT)
        except Exception:
            pass
        try:
            if base_tree.exists():
                _git(repo, "worktree", "remove", "--force", str(base_tree))
        except Exception:
            pass
        try:
            if base_tree.exists():
                shutil.rmtree(base_tree, ignore_errors=True)
        except Exception:
            pass
        try:
            _git(repo, "worktree", "prune")
        except Exception:
            pass


def check(
    led: Any,
    repo: Path,
    task: dict[str, Any],
    branch: str,
    worktree: Path,
    diff_text: str,
    *,
    log: Any = None,
) -> dict[str, Any] | None:
    """Run the web gate for a candidate whose diff touches web/; None when it does not apply."""
    web_files = touched_web_files(diff_text)
    if not web_files:
        return None
    try:
        merged = sandbox.git(repo, "merge-base", "HEAD", branch)
        base = (merged.stdout or "").strip() if merged.returncode == 0 else ""
    except Exception:
        base = ""
    added_tests: list[str] = []
    if base:
        try:
            diff = sandbox.git(
                repo, "-c", "core.quotepath=false", "diff", "--name-status", base, branch, "--", "web"
            )
            status = (diff.stdout or "") if diff.returncode == 0 else ""
        except Exception:
            status = ""
        added_tests = added_web_test_files(status)
    static = {
        "cjk": cjk_violations(diff_text),
        "i18n": i18n_problems(Path(worktree)),
        "test_shape": added_web_test_problems(Path(worktree), added_tests),
    }
    report: dict[str, Any] = {
        "ok": not any(static.values()),
        "reason": "",
        "web_files": web_files,
        "static": static,
        "node": {"ran": False, "skipped": "not attempted", "ok": True},
        "built_out": "",
        "skipped": "",
    }
    if not report["ok"]:
        report["reason"] = "web static gate: " + "; ".join(
            f"{name}={items[:3]}" for name, items in static.items() if items
        )
    elif runtime_settings.get_bool(led, "web.node_gate", True):
        available, why = node_available(repo)
        if not available:
            report["node"] = {"ran": False, "skipped": why, "ok": True}
            report["skipped"] = why
        else:
            node = node_checks(
                Path(worktree), repo, build=runtime_settings.get_bool(led, "web.build_gate", True), test_files=added_tests
            )
            if node.get("ran") and base and added_tests:
                node["base_fail"] = base_fail_check(Path(repo), Path(worktree), base, added_tests)
            report["node"] = node
            report["built_out"] = str(node.get("built_out") or "")
            if not node.get("ok", True):
                failed = [name for name, item in (node.get("results") or {}).items() if not item.get("ok")]
                report["ok"] = False
                report["reason"] = "web node gate failed: " + ", ".join(failed or ["unknown"])
            elif (node.get("base_fail") or {}).get("ok") is False:
                report["ok"] = False
                report["reason"] = "web proof gate: new test already passes on base"
    led.audit(
        "steward",
        "web_gate",
        f"task:{task.get('id')}",
        {
            "ok": report["ok"],
            "reason": str(report["reason"])[:200],
            "skipped": str(report["skipped"])[:200],
            "web_files": web_files[:8],
            "node_ran": bool(report["node"].get("ran")),
            "node_skipped": str(report["node"].get("skipped", ""))[:120],
        },
    )
    if log is not None and not report["ok"]:
        log(f"[steward] web gate rejected task #{task.get('id')}: {report['reason'][:200]}")
    return report
