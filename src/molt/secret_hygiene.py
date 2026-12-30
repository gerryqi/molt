"""Secret / sensitive-value hygiene checks and redaction (B-10).

Checks (no encryption, checks only):
  * repository scan of production paths (src/ scripts/ requirements/) for credential-like strings;
  * `.env` must be git-ignored and never tracked;
  * state directory must not contain `.env` files, version snapshots or non-sqlite backup payloads;
  * ledger scan across knowledge/events/requirements/tasks free-text columns.

`redact_text` is also used by Ledger.audit so audit details never persist credentials.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

REDACTED = "[REDACTED]"

SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16})\b"),
    re.compile(r"(?i)\bAuthorization\s*[:=]\s*Bearer\s+[A-Za-z0-9._\-]{12,}"),
    re.compile(r"(?i)\b(?:api[_-]?key|secret|password|passwd|access[_-]?token)\s*[:=]\s*['\"]?[A-Za-z0-9_\-./+=]{10,}"),
    re.compile(r"(?i)\bMOLT_LLM_API_KEY\s*=\s*[^\s#]+"),
)
SAFE_PLACEHOLDERS = ("[REDACTED]", "[redacted]", "***", "xxx")
SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", ".mypy_cache", ".ruff_cache", "web", "state", "tests"}
TEXT_SUFFIXES = {".py", ".md", ".txt", ".json", ".yml", ".yaml", ".toml", ".sh", ".bat", ".example", ".cfg", ".ini"}


def redact_text(text: str) -> str:
    """Replace credential-like substrings with [REDACTED]."""
    cleaned = str(text or "")
    for pattern in SECRET_PATTERNS:
        cleaned = pattern.sub(REDACTED, cleaned)
    return cleaned


def find_secrets(text: str) -> list[str]:
    """Return short descriptions of credential-like matches (redacted for safe reporting)."""
    hits: list[str] = []
    raw = str(text or "")
    for pattern in SECRET_PATTERNS:
        for match in pattern.finditer(raw):
            value = match.group(0)
            if any(marker in value for marker in SAFE_PLACEHOLDERS):
                continue
            hits.append(f"matched {pattern.pattern[:32]}... ({len(value)} chars)")
    return hits


def has_secret(text: str) -> bool:
    return bool(find_secrets(text))


def scan_text(label: str, text: str) -> list[str]:
    return [f"{label}: {hit}" for hit in find_secrets(text)]


def scan_ledger(ledger: Any) -> list[str]:
    """Scan ledger free-text columns for secret-like values."""
    violations: list[str] = []
    tables: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("knowledge", ("content", "refs")),
        ("events", ("details_json",)),
        ("requirements", ("title", "source_url", "motivation")),
        ("tasks", ("title", "instructions", "result_summary", "verdict")),
        ("artifacts", ("summary", "path")),
        ("proposals", ("payload_json",)),
    )
    for table, columns in tables:
        try:
            rows = ledger.rows(f"SELECT id, {', '.join(columns)} FROM {table}")
        except Exception:
            continue
        for row in rows:
            for column in columns:
                value = row.get(column)
                if value is None:
                    continue
                violations.extend(scan_text(f"ledger:{table}#{row['id']}.{column}", str(value)))
    return violations


def scan_state(state_dir: Path | str) -> list[str]:
    """Ensure .env never lands in state snapshots/backups and backups stay sqlite-only."""
    violations: list[str] = []
    root = Path(state_dir)
    if not root.exists():
        return violations
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if path.name == ".env" or path.name.startswith(".env."):
            if path.suffix in (".example", ".sample", ".template"):
                # Git-tracked credential template — appears in every checkout under
                # state/ (e.g. artisan worktrees). Tolerate the name, still scan content.
                try:
                    violations.extend(
                        scan_text(
                            f"state: secret in env template {path}",
                            path.read_text(encoding="utf-8", errors="ignore"),
                        )
                    )
                except OSError:
                    violations.append(f"state: unreadable env file {path}")
            else:
                violations.append(f"state: forbidden env file {path}")
        if root / "backups" in path.parents and path.suffix not in (".sqlite", ".db"):
            violations.append(f"state: non-sqlite backup payload {path}")
    return violations


def _git(repo_root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )


def scan_repo(repo_root: Path | str) -> dict[str, Any]:
    """Scan production paths + git tracking rules; returns violations and stats."""
    root = Path(repo_root)
    violations: list[str] = []
    gitignore = root / ".gitignore"
    gitignore_text = gitignore.read_text(encoding="utf-8") if gitignore.is_file() else ""
    if ".env" not in gitignore_text:
        violations.append("repo: .gitignore does not ignore .env")
    if (root / ".git").exists():
        tracked = _git(root, "ls-files", "--", ".env")
        if tracked.returncode == 0 and tracked.stdout.strip():
            violations.append("repo: .env is tracked by git")
        ignored = _git(root, "check-ignore", "-q", ".env")
        if ignored.returncode != 0:
            violations.append("repo: .env is not ignored by git")
    checked_files = 0
    scan_roots = [root / "src", root / "scripts", root / "requirements"]
    for base in scan_roots:
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if not path.is_file() or any(part in SKIP_DIRS for part in path.parts):
                continue
            if path.suffix not in TEXT_SUFFIXES and path.name not in ("Dockerfile",):
                continue
            checked_files += 1
            try:
                content = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            rel = path.relative_to(root)
            violations.extend(scan_text(f"repo:{rel}", content))
    return {"ok": not violations, "violations": violations, "checked_files": checked_files}


def scan_all(repo_root: Path | str, ledger_path: Path | str | None = None, state_dir: Path | str | None = None) -> dict[str, Any]:
    repo = scan_repo(repo_root)
    violations = list(repo["violations"])
    state_violations = scan_state(state_dir) if state_dir else []
    violations.extend(state_violations)
    ledger_violations: list[str] = []
    if ledger_path and Path(ledger_path).is_file():
        from .ledger import Ledger

        led = Ledger(str(ledger_path))
        try:
            ledger_violations = scan_ledger(led)
        finally:
            led.close()
    violations.extend(ledger_violations)
    return {
        "ok": not violations,
        "violations": violations,
        "checked_files": repo["checked_files"],
        "ledger_violations": ledger_violations,
        "state_violations": state_violations,
    }


def to_json(result: dict[str, Any]) -> str:
    return json.dumps(result, ensure_ascii=False, indent=2)
