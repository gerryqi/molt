"""Structured log lines and daily log rotation for Molt roles (stdlib only).

Roles print through :func:`make_log` so every line carries an ISO timestamp, a level and the role name.
Rotation is owned by Anchor (it holds the child log handles): at startup it renames yesterday's files to
``<role>.<YYYY-MM-DD>.log`` and deletes rotated files older than :data:`LOG_RETENTION_DAYS`.
"""

from __future__ import annotations

import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, TextIO

LOG_RETENTION_DAYS = 14


def format_line(role: str, message: str, *, level: str = "INFO", timestamp: datetime | None = None) -> str:
    """Render one log line, e.g. ``2026-12-24T13:30:00+08:00 INFO    [scout] cycle done``."""
    ts = timestamp or datetime.now().astimezone()
    return f"{ts.isoformat(timespec='seconds')} {level.upper():<7} [{role}] {message}"


def make_log(role: str, *, level: str = "INFO", stream: TextIO | None = None) -> Callable[[str], None]:
    """Return a print-compatible logger prefixed with ISO time, level and role."""
    out: Any = stream if stream is not None else sys.stdout
    lvl = level.upper()

    def log(message: str) -> None:
        print(format_line(role, str(message), level=lvl), file=out, flush=True)

    return log


def _is_day(text: str) -> bool:
    try:
        date.fromisoformat(text)
        return True
    except ValueError:
        return False


def rotate_log_files(logs_dir: str | Path, *, keep_days: int = LOG_RETENTION_DAYS, today: date | None = None) -> list[str]:
    """Rotate stale ``<role>.log`` files and delete old rotations; returns the names it touched."""
    directory = Path(logs_dir)
    if not directory.is_dir():
        return []
    today = today or date.today()
    changed: list[str] = []
    for path in sorted(directory.glob("*.log")):
        parts = path.stem.split(".")
        if len(parts) > 1 and _is_day(parts[-1]):
            continue  # already rotated
        if datetime.fromtimestamp(path.stat().st_mtime).date() >= today:
            continue  # active file touched today
        target = path.with_name(f"{path.stem}.{datetime.fromtimestamp(path.stat().st_mtime).date().isoformat()}.log")
        try:
            if target.exists():
                path.unlink()
            else:
                path.replace(target)
            changed.append(target.name)
        except OSError:
            continue  # file held open by a running child; retry next startup
    for path in sorted(directory.glob("*.log")):
        parts = path.stem.split(".")
        if len(parts) < 2 or not _is_day(parts[-1]):
            continue
        try:
            day = date.fromisoformat(parts[-1])
        except ValueError:
            continue
        if (today - day).days > keep_days:
            try:
                path.unlink()
                changed.append(f"removed:{path.name}")
            except OSError:
                continue
    return changed
