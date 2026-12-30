"""Deterministic acceptance precheck: a card that says "add <path>" must have that path in the diff.

The steward review is an LLM call; a missing test file is a cheap, unambiguous miss that should not
cost a review round.  Only *creation* verbs are enforced ("新增/新建/创建/add/create/new file"), and
only the first path of that clause counts, so a card that merely mentions an existing file (context,
or a file it must not touch) is not falsely rejected.
"""

from __future__ import annotations

import fnmatch
import re
from typing import Any, Iterable

_CREATE_VERB_RE = re.compile(r"(新增|新建|创建|添加|add|create|new file)", re.IGNORECASE)
_PATH_RE = re.compile(
    r"(?:[A-Za-z0-9_.\-]+/)*[A-Za-z0-9_.*\-]+\.(?:py|md|json|ts|tsx|js|yml|yaml|toml|txt|sh)"
)
_CLAUSE_END_RE = re.compile(r"[，,；;。\n]")


def _paths_after_create_verb(line: str) -> list[str]:
    out: list[str] = []
    pos = 0
    while True:
        verb = _CREATE_VERB_RE.search(line, pos)
        if not verb:
            break
        tail = line[verb.end():]
        end = _CLAUSE_END_RE.search(tail)
        clause = tail[: end.start()] if end else tail
        path = _PATH_RE.search(clause)
        if path:
            cleaned = path.group(0).lstrip("./")
            if cleaned and cleaned not in out:
                out.append(cleaned)
        pos = verb.end()
    return out


def required_new_paths(acceptance: Iterable[Any] | None) -> list[str]:
    """Paths the acceptance criteria explicitly ask to create."""
    out: list[str] = []
    for item in acceptance or []:
        for path in _paths_after_create_verb(str(item)):
            if path not in out:
                out.append(path)
    return out


def _present(path: str, changed_files: list[str]) -> bool:
    for changed in changed_files:
        if changed == path or changed.endswith("/" + path):
            return True
        if any(ch in path for ch in "*?[") and fnmatch.fnmatch(changed, path):
            return True
    return False


def missing_new_paths(acceptance: Iterable[Any] | None, changed_files: Iterable[Any] | None) -> list[str]:
    """Creation paths from the acceptance criteria that the diff never adds."""
    changed = [str(c) for c in (changed_files or [])]
    return [path for path in required_new_paths(acceptance) if not _present(path, changed)]
