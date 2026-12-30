#!/usr/bin/env python3
"""Project task runner for Molt (stdlib only).

Usage:
    python scripts/tasks.py <task> [<task> ...]
    python scripts/tasks.py ci

Tasks: compile, test, test-auto, lint, i18n, typecheck, audit, redline, web-build, web-lint, web-test, web-e2e, web-bundle, web-ci, ci
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(SRC)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _tool(name: str) -> str:
    """Resolve a dev tool: project .venv first, then PATH, then `python -m <name>`."""
    venv = ROOT / ".venv" / ("Scripts" if os.name == "nt" else "bin") / (name + (".exe" if os.name == "nt" else ""))
    if venv.is_file():
        return str(venv)
    found = shutil.which(name)
    if found:
        return found
    return f"{sys.executable} -m {name}"


def run(name: str, cmd: list[str]) -> int:
    print(f"\n== {name}: {' '.join(cmd)}", flush=True)
    started = time.time()
    proc = subprocess.run(cmd, cwd=str(ROOT), env=_env())
    print(f"-- {name}: exit={proc.returncode} in {time.time() - started:.1f}s", flush=True)
    return proc.returncode


def cmd_compile() -> int:
    return run("compile", [sys.executable, "-m", "compileall", "-q", str(SRC)])


def cmd_test() -> int:
    return run("test", [sys.executable, "-m", "unittest", "discover", "-s", "tests"])


def cmd_test_auto() -> int:
    return run("test-auto", [sys.executable, "-m", "unittest", "discover", "-s", "tests/auto"])


def cmd_lint() -> int:
    ruff = _tool("ruff")
    args = ["check", "src", "tests", "scripts"]
    if ruff.endswith(" -m ruff"):
        return run("lint", [sys.executable, "-m", "ruff", *args])
    return run("lint", [ruff, *args])


def cmd_typecheck() -> int:
    mypy = _tool("mypy")
    if mypy.endswith(" -m mypy"):
        return run("typecheck", [sys.executable, "-m", "mypy"])
    return run("typecheck", [mypy])


def cmd_audit() -> int:
    print("\n== audit: verify ledger hash chain", flush=True)
    sys.path.insert(0, str(SRC))
    try:
        from molt.config import Settings
        from molt.ledger import Ledger
    except Exception as exc:  # pragma: no cover - environment problem
        print(f"-- audit: cannot import molt: {type(exc).__name__}: {exc}")
        return 1
    settings = Settings.load()
    led = Ledger(settings.ledger_path)
    try:
        ok = led.verify_audit()
        events = led.rows("SELECT COUNT(*) AS n FROM events")[0]["n"]
    finally:
        led.close()
    print(f"-- audit: verify_audit={ok} events={events} ledger={settings.ledger_path}")
    return 0 if ok else 1


def cmd_redline() -> int:
    return run("redline", [sys.executable, str(ROOT / "scripts" / "redline_check.py")])


def cmd_secret_hygiene() -> int:
    return run("secret-hygiene", [sys.executable, str(ROOT / "scripts" / "secret_hygiene.py")])


def cmd_milestones() -> int:
    return run("milestones", [sys.executable, str(ROOT / "scripts" / "verify_milestones.py")])


def cmd_i18n() -> int:
    return run("i18n", [sys.executable, str(ROOT / "scripts" / "check_i18n.py")])


def _run_shell(name: str, command: str, cwd: Path) -> int:
    print(f"\n== {name}: {command} (cwd={cwd})", flush=True)
    started = time.time()
    proc = subprocess.run(command, cwd=str(cwd), shell=True)
    print(f"-- {name}: exit={proc.returncode} in {time.time() - started:.1f}s", flush=True)
    return proc.returncode


def _npm_install_if_needed(web: Path) -> int:
    if (web / "node_modules").is_dir():
        return 0
    if not (web / "package.json").is_file():
        print("web: web/package.json not found")
        return 1
    install = "npm ci --no-audit --no-fund" if (web / "package-lock.json").is_file() else "npm install --no-audit --no-fund"
    return _run_shell("web-install", install, web)


def cmd_web_build() -> int:
    """Optional web pipeline: install from lockfile (npmmirror), typecheck, static export to web/out."""
    web = ROOT / "web"
    code = _npm_install_if_needed(web)
    if code != 0:
        return code
    for name, command in (("web-typecheck", "npm run typecheck"), ("web-build", "npm run build")):
        code = _run_shell(name, command, web)
        if code != 0:
            return code
    return 0


def cmd_web_lint() -> int:
    web = ROOT / "web"
    code = _npm_install_if_needed(web)
    return code if code != 0 else _run_shell("web-lint", "npm run lint", web)


def cmd_web_test() -> int:
    web = ROOT / "web"
    code = _npm_install_if_needed(web)
    return code if code != 0 else _run_shell("web-test", "npm run test", web)


def cmd_web_e2e() -> int:
    web = ROOT / "web"
    code = _npm_install_if_needed(web)
    return code if code != 0 else _run_shell("web-e2e", "npm run e2e", web)


def cmd_web_bundle() -> int:
    """First-load JS gzip budget (skips cleanly when web/out has not been built)."""
    return run("web-bundle", [sys.executable, str(ROOT / "scripts" / "check_bundle.py")])


def cmd_web_ci() -> int:
    """Full web quality gate: lint + vitest + typecheck + build + bundle budget + Playwright e2e."""
    web = ROOT / "web"
    code = _npm_install_if_needed(web)
    if code != 0:
        return code
    for name, command in (
        ("web-lint", "npm run lint"),
        ("web-test", "npm run test"),
        ("web-typecheck", "npm run typecheck"),
        ("web-build", "npm run build"),
    ):
        code = _run_shell(name, command, web)
        if code != 0:
            return code
    code = cmd_web_bundle()
    if code != 0:
        return code
    return _run_shell("web-e2e", "npm run e2e", web)


TASKS = {
    "compile": cmd_compile,
    "test": cmd_test,
    "test-auto": cmd_test_auto,
    "lint": cmd_lint,
    "i18n": cmd_i18n,
    "typecheck": cmd_typecheck,
    "audit": cmd_audit,
    "redline": cmd_redline,
    "web-build": cmd_web_build,
    "web-lint": cmd_web_lint,
    "web-test": cmd_web_test,
    "web-e2e": cmd_web_e2e,
    "web-bundle": cmd_web_bundle,
    "web-ci": cmd_web_ci,
    "secret-hygiene": cmd_secret_hygiene,
    "milestones": cmd_milestones,
}
CI_ORDER = [
    "compile",
    "test",
    "test-auto",
    "lint",
    "i18n",
    "web-lint",
    "web-test",
    "web-bundle",
    "typecheck",
    "audit",
    "redline",
    "secret-hygiene",
]


def cmd_ci() -> int:
    results: list[tuple[str, int, float]] = []
    for name in CI_ORDER:
        started = time.time()
        code = TASKS[name]()
        results.append((name, code, time.time() - started))
        if code != 0:
            break
    print("\n== ci summary")
    for name, code, elapsed in results:
        print(f"   {name:<10} {'PASS' if code == 0 else 'FAIL'}  {elapsed:.1f}s")
    if len(results) < len(CI_ORDER):
        print(f"   skipped: {', '.join(CI_ORDER[len(results):])}")
    return 0 if all(code == 0 for _, code, _ in results) and len(results) == len(CI_ORDER) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Molt task runner")
    parser.add_argument("tasks", nargs="+", choices=[*TASKS.keys(), "ci", "list"], help="task name(s)")
    args = parser.parse_args()
    if "list" in args.tasks:
        print("\n".join([*TASKS.keys(), "ci"]))
        return 0
    if "ci" in args.tasks:
        return cmd_ci()
    for name in args.tasks:
        code = TASKS[name]()
        if code != 0:
            return code
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
