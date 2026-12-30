"""Maintenance helpers: ledger backup/restore and retention pruning (stdlib only).

Backups are created with ``VACUUM INTO`` (consistent snapshot even while roles are writing) and verified with
an integrity check plus a hash-chain audit on a scratch copy. Restores keep a safety copy of the current ledger
first and refuse backups whose hash chain is broken.
"""

from __future__ import annotations

import shutil
import sqlite3
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import sandbox
from .config import Settings
from .ledger import Ledger, utcnow

BACKUP_PREFIX = "ledger-"
DEFAULT_KEEP_BACKUPS = 10
DEFAULT_KEEP_VERSIONS = 5
DEFAULT_ARTIFACT_TTL_DAYS = 14
TERMINAL_TASK_STATUSES = ("merged", "rejected", "failed", "superseded")


def backups_dir(settings: Settings) -> Path:
    return Path(settings.state_dir) / "backups"


def _timestamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S", time.localtime())


def _free_name(directory: Path, label: str) -> Path:
    suffix = f"-{label}" if label else ""
    target = directory / f"{BACKUP_PREFIX}{_timestamp()}{suffix}.sqlite"
    counter = 1
    while target.exists():
        target = directory / f"{BACKUP_PREFIX}{_timestamp()}{suffix}-{counter}.sqlite"
        counter += 1
    return target


def verify_backup(path: str | Path) -> dict[str, Any]:
    """Check integrity and hash chain of a ledger file (on a scratch copy, never mutating the source)."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"backup not found: {path}")
    conn = sqlite3.connect(str(path))
    try:
        integrity = str(conn.execute("PRAGMA integrity_check").fetchone()[0])
        version = int(conn.execute("PRAGMA user_version").fetchone()[0] or 0)
    finally:
        conn.close()
    audit_ok = False
    if integrity == "ok":
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "verify.sqlite"
            shutil.copy2(path, copy)
            led = Ledger(str(copy))
            try:
                audit_ok = bool(led.verify_audit())
            finally:
                led.close()
    return {
        "path": str(path),
        "bytes": path.stat().st_size,
        "integrity": integrity,
        "schema_version": version,
        "audit_ok": audit_ok,
    }


def list_backups(settings: Settings) -> list[Path]:
    directory = backups_dir(settings)
    if not directory.is_dir():
        return []
    return sorted(directory.glob(f"{BACKUP_PREFIX}*.sqlite"), key=lambda p: (p.stat().st_mtime, p.name))


def prune_backups(settings: Settings, *, keep: int = DEFAULT_KEEP_BACKUPS) -> list[str]:
    """Delete oldest backups so that at most ``keep`` remain (keeps at least the newest one)."""
    backups = list_backups(settings)
    keep = max(1, int(keep))
    removed: list[str] = []
    for path in backups[:-keep] if len(backups) > keep else []:
        try:
            path.unlink()
            removed.append(path.name)
        except OSError:
            continue
    return removed


def backup_ledger(settings: Settings, *, keep: int = DEFAULT_KEEP_BACKUPS, label: str = "") -> dict[str, Any]:
    """Create and verify a backup snapshot of the ledger, then prune old backups."""
    ledger_path = Path(settings.ledger_path)
    if not ledger_path.is_file():
        raise FileNotFoundError(f"ledger not found: {ledger_path}")
    directory = backups_dir(settings)
    directory.mkdir(parents=True, exist_ok=True)
    target = _free_name(directory, label)
    conn = sqlite3.connect(str(ledger_path), timeout=30)
    try:
        quick = str(conn.execute("PRAGMA quick_check").fetchone()[0])
        if quick != "ok":
            raise RuntimeError(f"ledger quick_check failed: {quick}")
        conn.execute("VACUUM INTO ?", (str(target),))
    finally:
        conn.close()
    info = verify_backup(target)
    info["pruned"] = prune_backups(settings, keep=keep)
    return info


def restore_ledger(settings: Settings, backup_path: str | Path, *, keep: int = DEFAULT_KEEP_BACKUPS) -> dict[str, Any]:
    """Restore the ledger from a verified backup, keeping a safety copy of the current ledger."""
    backup = Path(backup_path)
    info = verify_backup(backup)
    if info["integrity"] != "ok":
        raise ValueError(f"backup integrity check failed: {info['integrity']}")
    if not info["audit_ok"]:
        raise ValueError("backup hash chain is broken; refusing to restore")
    ledger_path = Path(settings.ledger_path)
    safety = None
    if ledger_path.is_file():
        safety = backup_ledger(settings, keep=keep, label="pre-restore")
    source = sqlite3.connect(f"file:{backup.as_posix()}?mode=ro", uri=True)
    target = sqlite3.connect(str(ledger_path), timeout=30)
    try:
        source.backup(target)
        target.commit()
    finally:
        target.close()
        source.close()
    for suffix in ("-wal", "-shm"):
        stale = Path(str(ledger_path) + suffix)
        if stale.exists():
            try:
                stale.unlink()
            except OSError:
                pass
    led = Ledger(str(ledger_path))
    try:
        audit_ok = bool(led.verify_audit())
        schema_version = int(led.schema_version)
    finally:
        led.close()
    return {
        "restored_from": str(backup),
        "safety_backup": safety["path"] if safety else "",
        "audit_ok": audit_ok,
        "schema_version": schema_version,
    }


def _dir_bytes(path: Path) -> int:
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def _parse_iso(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def retention_plan(
    settings: Settings,
    *,
    keep_versions: int = DEFAULT_KEEP_VERSIONS,
    keep_backups: int = DEFAULT_KEEP_BACKUPS,
    artifact_ttl_days: int = DEFAULT_ARTIFACT_TTL_DAYS,
    now: float | None = None,
) -> dict[str, Any]:
    """Compute what retention would remove. Read-only: call ``apply_retention`` to execute."""
    now = time.time() if now is None else now
    keep_versions = max(1, int(keep_versions))
    keep_backups = max(1, int(keep_backups))
    plan: dict[str, Any] = {
        "versions": {"keep": [], "remove": []},
        "artifacts": [],
        "worktrees": [],
        "backups": [],
        "reclaim_bytes": 0,
    }

    led = Ledger(settings.ledger_path)
    try:
        protected = {
            led.get_meta(key)
            for key in ("active_version", "previous_version", "pending_version", "pending_previous")
            if led.get_meta(key)
        }
        tasks = {int(row["id"]): row for row in led.rows("SELECT id, status, updated_at FROM tasks")}
    finally:
        led.close()

    # --- versions: always keep meta-referenced snapshots + the newest N -------------------------------
    versions_root = sandbox.versions_root(settings.repo_root)
    if versions_root.is_dir():
        entries = [p for p in versions_root.iterdir() if p.is_dir()]
        entries.sort(key=lambda p: (p.stat().st_mtime, p.name), reverse=True)
        keep = set(protected) | {p.name for p in entries[:keep_versions]}
        for entry in sorted(entries, key=lambda p: p.name):
            if entry.name in keep:
                plan["versions"]["keep"].append(entry.name)
            else:
                size = _dir_bytes(entry)
                plan["versions"]["remove"].append({"name": entry.name, "bytes": size})
                plan["reclaim_bytes"] += size

    # --- artifacts: remove folders of terminal tasks older than the TTL ------------------------------
    artifacts_root = Path(settings.state_dir) / "artifacts"
    if artifacts_root.is_dir():
        ttl_seconds = max(0, int(artifact_ttl_days)) * 86400
        for entry in sorted(artifacts_root.glob("task-*")):
            if not entry.is_dir():
                continue
            try:
                task_id = int(entry.name.split("-", 1)[1])
            except (IndexError, ValueError):
                continue
            task = tasks.get(task_id)
            if task is None or task["status"] not in TERMINAL_TASK_STATUSES:
                continue
            updated = _parse_iso(task.get("updated_at", ""))
            age = now - updated.timestamp() if updated else now
            if ttl_seconds and age < ttl_seconds:
                continue
            size = _dir_bytes(entry)
            plan["artifacts"].append({"name": entry.name, "bytes": size, "status": task["status"]})
            plan["reclaim_bytes"] += size

    # --- worktrees: remove folders of finished tasks --------------------------------------------------
    worktrees_root = Path(settings.state_dir) / "worktrees"
    if worktrees_root.is_dir():
        for entry in sorted(worktrees_root.glob("task-*")):
            if not entry.is_dir():
                continue
            try:
                task_id = int(entry.name.split("-", 1)[1])
            except (IndexError, ValueError):
                continue
            task = tasks.get(task_id)
            if task is not None and task["status"] in TERMINAL_TASK_STATUSES:
                plan["worktrees"].append(entry.name)
                plan["reclaim_bytes"] += _dir_bytes(entry)

    # --- backups: keep the newest N -------------------------------------------------------------------
    backups = list_backups(settings)
    if len(backups) > keep_backups:
        for path in backups[:-keep_backups]:
            plan["backups"].append(path.name)
            plan["reclaim_bytes"] += path.stat().st_size

    return plan


def apply_retention(settings: Settings, plan: dict[str, Any]) -> dict[str, Any]:
    """Execute a retention plan produced by ``retention_plan``."""
    removed: dict[str, list[str]] = {"versions": [], "artifacts": [], "worktrees": [], "backups": [], "errors": []}
    versions_root = sandbox.versions_root(settings.repo_root)
    for item in plan.get("versions", {}).get("remove", []):
        target = versions_root / item["name"]
        try:
            shutil.rmtree(target)
            removed["versions"].append(item["name"])
        except OSError as exc:
            removed["errors"].append(f"version {item['name']}: {exc}")
    for item in plan.get("artifacts", []):
        target = Path(settings.state_dir) / "artifacts" / item["name"]
        try:
            shutil.rmtree(target)
            removed["artifacts"].append(item["name"])
        except OSError as exc:
            removed["errors"].append(f"artifact {item['name']}: {exc}")
    for name in plan.get("worktrees", []):
        target = Path(settings.state_dir) / "worktrees" / name
        try:
            proc = sandbox.git(settings.repo_root, "worktree", "remove", "--force", str(target))
            if proc.returncode != 0 or target.exists():
                shutil.rmtree(target)
            removed["worktrees"].append(name)
        except OSError as exc:
            removed["errors"].append(f"worktree {name}: {exc}")
    if removed["worktrees"]:
        sandbox.git(settings.repo_root, "worktree", "prune")
    for name in plan.get("backups", []):
        target = backups_dir(settings) / name
        try:
            target.unlink()
            removed["backups"].append(name)
        except OSError as exc:
            removed["errors"].append(f"backup {name}: {exc}")
    return removed


def summary_timestamp() -> str:
    """UTC timestamp helper used in CLI reports."""
    return utcnow()
