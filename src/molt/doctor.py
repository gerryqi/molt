"""Health checks shared by ``molt doctor`` and the dashboard ``/api/ready`` endpoint (stdlib only).

Each check returns ``{"name", "ok", "required", "detail"}``. Only failed *required* checks make the system
not ready; optional checks (env file, LLM key, heartbeats while halted) are reported as warnings.
"""

from __future__ import annotations

import shutil
import sqlite3
import time
from pathlib import Path
from typing import Any

from . import sandbox
from .config import Settings
from .ledger import SCHEMA_VERSION, Ledger

ROLES = ("scout", "steward", "artisan")
HEARTBEAT_MAX_AGE = {"scout": 420.0, "steward": 120.0, "artisan": 120.0}
MIN_FREE_MB = 100


def _check(name: str, ok: bool, detail: str, *, required: bool = True) -> dict[str, Any]:
    return {"name": name, "ok": bool(ok), "required": bool(required), "detail": detail}


def _state_dir_writable(state_dir: Path) -> tuple[bool, str]:
    probe = state_dir / ".write-probe"
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True, f"{state_dir} writable"
    except OSError as exc:
        return False, f"{state_dir} not writable: {exc}"


def _ledger_writable(path: str) -> tuple[bool, str]:
    try:
        conn = sqlite3.connect(path, timeout=2)
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("ROLLBACK")
            return True, "write lock acquired and released"
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return False, f"cannot acquire write lock: {exc}"


def collect_checks(settings: Settings | None = None, *, ledger: Ledger | None = None) -> list[dict[str, Any]]:
    settings = settings or Settings.load()
    checks: list[dict[str, Any]] = []

    state_dir = Path(settings.state_dir)
    ok, detail = _state_dir_writable(state_dir)
    checks.append(_check("state_dir_writable", ok, detail))

    env_file = Path(settings.repo_root) / ".env"
    checks.append(
        _check(
            "env_file",
            env_file.is_file(),
            f"{env_file} present" if env_file.is_file() else f"{env_file} missing (using defaults)",
            required=False,
        )
    )
    checks.append(
        _check(
            "llm_api_key",
            bool(settings.llm_api_key),
            "MOLT_LLM_API_KEY set" if settings.llm_api_key else "MOLT_LLM_API_KEY missing",
            required=False,
        )
    )

    own_ledger = ledger is None
    led = ledger
    halted = False
    active = ""
    try:
        if led is None:
            led = Ledger(settings.ledger_path)
        quick = str(led.conn.execute("PRAGMA quick_check").fetchone()[0])
        version = int(led.conn.execute("PRAGMA user_version").fetchone()[0] or 0)
        audit_ok = bool(led.verify_audit())
        halted = led.get_meta("molt_halted", "") == "1"
        active = led.get_meta("active_version", "")
        checks.append(_check("ledger_integrity", quick == "ok", f"quick_check={quick}"))
        ok_w, detail_w = _ledger_writable(settings.ledger_path)
        checks.append(_check("ledger_writable", ok_w, detail_w))
        checks.append(
            _check(
                "ledger_schema",
                version == SCHEMA_VERSION,
                f"user_version={version} expected={SCHEMA_VERSION}",
            )
        )
        checks.append(_check("ledger_audit", audit_ok, "hash chain verified" if audit_ok else "hash chain broken"))
        checks.append(_check("active_version", bool(active), active or "no active_version in meta"))
        snapshot = sandbox.version_src(settings.repo_root, active) if active else None
        snapshot_ok = bool(snapshot and (snapshot / "molt").is_dir())
        checks.append(_check("active_snapshot", snapshot_ok, str(snapshot) if snapshot else "no active version"))
        for role in ROLES:
            beat = sandbox.read_heartbeat(led, role)
            age = None if beat is None else round(time.time() - beat[1], 1)
            fresh = age is not None and age <= HEARTBEAT_MAX_AGE[role]
            if halted:
                checks.append(
                    _check(
                        f"heartbeat_{role}",
                        True,
                        f"loop halted (molt_halted=1); last heartbeat age={age}s" if age is not None else "loop halted",
                        required=False,
                    )
                )
            else:
                checks.append(
                    _check(
                        f"heartbeat_{role}",
                        fresh,
                        f"age={age}s (max {int(HEARTBEAT_MAX_AGE[role])}s)" if age is not None else "no heartbeat",
                    )
                )
    finally:
        if own_ledger and led is not None:
            led.close()

    try:
        usage = shutil.disk_usage(str(state_dir))
        free_mb = usage.free // (1024 * 1024)
        checks.append(_check("disk_free", free_mb >= MIN_FREE_MB, f"{free_mb} MB free (min {MIN_FREE_MB} MB)"))
    except OSError as exc:
        checks.append(_check("disk_free", False, f"disk usage unavailable: {exc}"))

    return checks


def ready(checks: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    checks = collect_checks() if checks is None else checks
    failed = [c["name"] for c in checks if c["required"] and not c["ok"]]
    return {"ok": not failed, "failed": failed, "checks": checks}


def warnings(checks: list[dict[str, Any]]) -> list[str]:
    return [c["name"] for c in checks if (not c["required"]) and not c["ok"]]


def format_report(checks: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for item in checks:
        level = "OK" if item["ok"] else ("FAIL" if item["required"] else "WARN")
        lines.append(f"[{level:<4}] {item['name']}: {item['detail']}")
    failed = [c["name"] for c in checks if c["required"] and not c["ok"]]
    warned = warnings(checks)
    lines.append(
        f"\ndoctor: {'READY' if not failed else 'NOT READY'}"
        + (f" | failed: {', '.join(failed)}" if failed else "")
        + (f" | warnings: {', '.join(warned)}" if warned else "")
    )
    return "\n".join(lines)
