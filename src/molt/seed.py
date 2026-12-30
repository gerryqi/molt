"""Seed: human-authored goal / constraints / success criteria stored in seed/SEED.md.

Parsed into a dict and versioned in the Ledger (a new row is recorded whenever the file content
changes), so the whole loop can reference the exact seed version it was working from.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

SEED_RELPATH = Path("seed") / "SEED.md"


def parse_seed(text: str) -> dict[str, Any]:
    """Parse SEED.md: top `key: value` fields plus `## 标题` sections (bullets or paragraphs)."""
    meta: dict[str, str] = {}
    sections: dict[str, list[str]] = {}
    current = ""
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("## "):
            current = line[3:].strip()
            sections.setdefault(current, [])
            continue
        if not current:
            if line.startswith("#") or ":" not in line:
                continue
            key, value = line.split(":", 1)
            meta[key.strip().lower()] = value.strip()
            continue
        sections[current].append(line)

    def section_lines(name: str) -> list[str]:
        out: list[str] = []
        for key, lines in sections.items():
            if name in key:
                out.extend(lines)
        return out

    def bullets(name: str) -> list[str]:
        items: list[str] = []
        for line in section_lines(name):
            stripped = line.strip()
            if stripped.startswith(("- ", "* ")):
                item = stripped[2:].strip()
                if item:
                    items.append(item)
        return items

    def paragraph(name: str) -> str:
        return "\n".join(line.rstrip() for line in section_lines(name) if line.strip()).strip()

    return {
        "mode": meta.get("mode", "self"),
        "workspace": meta.get("workspace", "."),
        "updated": meta.get("updated", ""),
        "goal": paragraph("目标"),
        "success_criteria": bullets("成功标准"),
        "red_lines": bullets("红线"),
        "initial_features": bullets("首批功能点"),
    }


def load_seed(repo_root: str | Path) -> dict[str, Any]:
    path = Path(repo_root) / SEED_RELPATH
    if not path.is_file():
        return {
            "present": False,
            "path": str(path),
            "sha256": "",
            "content": "",
            "mode": "self",
            "workspace": ".",
            "updated": "",
            "goal": "",
            "success_criteria": [],
            "red_lines": [],
            "initial_features": [],
        }
    text = path.read_text(encoding="utf-8")
    parsed = parse_seed(text)
    parsed.update(
        {
            "present": True,
            "path": str(path),
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "content": text,
        }
    )
    return parsed


def scope_info(seed: dict[str, Any], workspace_id: str | None) -> dict[str, Any]:
    """Fill mode/workspace defaults for incubated seeds that omit the header fields."""
    if not workspace_id or workspace_id == "self":
        return seed
    out = dict(seed)
    if str(out.get("mode", "self") or "self") == "self" and str(out.get("workspace", "") or "") in ("", "."):
        out["mode"] = "nova"
        out["workspace"] = workspace_id
    return out


def ensure_seed_version(ledger: Any, seed: dict[str, Any], *, workspace_id: str | None = None) -> int:
    """Record a new seed version in the Ledger when the seed file changed; return current version."""
    if not seed.get("present"):
        current = ledger.get_seed_current(workspace_id)
        return int(current["version"]) if current else 0
    last = ledger.get_seed_current(workspace_id)
    if last and last["sha256"] == seed["sha256"]:
        return int(last["version"])
    version = int(last["version"]) + 1 if last else 1
    ledger.record_seed(
        version=version,
        sha256=seed["sha256"],
        path=seed["path"],
        mode=seed["mode"],
        workspace=seed["workspace"],
        content=seed.get("content", ""),
        workspace_id=workspace_id,
    )
    ledger.audit(
        "system",
        "seed_recorded",
        f"seed:v{version}",
        {"sha256": seed["sha256"][:16], "mode": seed["mode"], "workspace": seed["workspace"]},
        workspace_id=workspace_id,
    )
    return version
