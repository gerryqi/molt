#!/usr/bin/env python3
"""Export redacted API fixtures for the web test suites (vitest/MSW + Playwright stub server).

The fixtures are real *shapes* captured from a ledger, with every free-text / secret-bearing field replaced by
``[redacted]`` so no requirement copy, artifact content, URLs, e-mails or filesystem paths land in git.

Usage: python scripts/export_web_fixtures.py [--out web/src/test/fixtures]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from molt import api  # noqa: E402
from molt.config import Settings  # noqa: E402
from molt.summary import collect_summary  # noqa: E402

DEFAULT_OUT = ROOT / "web" / "src" / "test" / "fixtures"

REDACTED = "[redacted]"
# Free-text or secret-bearing keys whose values are always replaced.
SENSITIVE_KEYS = {
    "title",
    "req_title",
    "motivation",
    "result_summary",
    "verdict",
    "instructions",
    "content",
    "summary",
    "details",
    "markdown",
    "goal",
    "success_criteria",
    "red_lines",
    "doing",
    "detail",
    "acceptance",
    "change_points",
    "source_url",
    "refs",
    "md_path",
    "worktree",
    "artifact_path",
    "path",
    "error",
    "sha256",
    "cursors",  # arxiv query strings are user config; keep them out of fixtures
}
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
URL_RE = re.compile(r"https?://[^\s\"'<>\\]+")
WIN_PATH_RE = re.compile(r"[A-Za-z]:\\[^\s\"'<>]*")
LONG_TOKEN_RE = re.compile(r"\b[A-Za-z0-9_+/=-]{32,}\b")


class Redactor:
    def __init__(self) -> None:
        self.count = 0

    def clean(self, value: Any, key: str | None = None) -> Any:
        if isinstance(value, dict):
            return {k: self.clean(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [self.clean(item, key) for item in value]
        if isinstance(value, str):
            if key == "details":
                self.count += 1
                return '{"redacted": true}' if value.lstrip().startswith("{") else REDACTED
            if key in SENSITIVE_KEYS and value:
                self.count += 1
                return REDACTED
            cleaned = value
            for pattern in (EMAIL_RE, URL_RE, WIN_PATH_RE, LONG_TOKEN_RE):
                new = pattern.sub(REDACTED, cleaned)
                if new != cleaned:
                    self.count += 1
                    cleaned = new
            return cleaned
        return value


def _first(values: list[dict[str, Any]], key: str, default: Any = None) -> Any:
    return values[0].get(key, default) if values else default


def build_fixtures(settings: Settings) -> tuple[dict[str, Any], int]:
    redactor = Redactor()
    fixtures: dict[str, Any] = {}

    fixtures["summary"] = collect_summary(settings)
    reqs = api.list_requirements(settings, limit=15)
    fixtures["requirements"] = reqs

    req_id = _first(reqs["items"], "req_id")
    fixtures["requirement_detail"] = api.get_requirement(settings, req_id) if req_id else None

    tasks = api.list_tasks(settings, limit=15)
    fixtures["tasks"] = tasks
    task_detail = None
    candidate_ids = [item.get("id") for item in (tasks.get("items") or []) if item.get("id") is not None]
    # newest task that already produced artifacts (leased/queued tasks have none yet)
    for candidate_id in candidate_ids:
        candidate = api.get_task(settings, int(candidate_id))
        if candidate.get("artifacts"):
            task_detail = candidate
            break
    if task_detail is None and candidate_ids:
        task_detail = api.get_task(settings, int(candidate_ids[0]))
    task_id = task_detail["task"]["id"] if task_detail else None
    fixtures["task_detail"] = task_detail
    artifact = None
    if task_detail:
        artifact_rows = task_detail.get("artifacts") or []
        names = [row["name"] for row in artifact_rows]
        preferred = next((n for n in names if n == "diff.patch"), None) or (names[0] if names else None)
        if preferred:
            try:
                artifact = api.read_artifact(settings, int(task_id), preferred)
            except api.NotFound:
                artifact = None
    fixtures["artifact"] = artifact

    fixtures["events"] = api.list_events(settings, limit=api.MAX_LIMIT)
    fixtures["features"] = api.get_features(settings)
    fixtures["seed"] = api.get_seed(settings)
    fixtures["versions"] = api.list_versions(settings)
    fixtures["knowledge"] = api.list_knowledge(settings, limit=api.MAX_LIMIT)
    fixtures["sources"] = api.get_sources(settings)
    fixtures["ops"] = api.get_ops(settings)

    cleaned = {name: redactor.clean(payload) for name, payload in fixtures.items()}
    return cleaned, redactor.count


def export_fixtures(settings: Settings, out_dir: str | Path = DEFAULT_OUT) -> dict[str, int]:
    """Write all fixtures into ``out_dir``; returns ``{name: bytes}`` written."""
    fixtures, _redactions = build_fixtures(settings)
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    written: dict[str, int] = {}
    for name, payload in fixtures.items():
        text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        path = directory / f"{name}.json"
        path.write_text(text, encoding="utf-8")
        written[name] = len(text.encode("utf-8"))
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export redacted web test fixtures from the ledger")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    settings = Settings.load()
    try:
        fixtures, redactions = build_fixtures(settings)
    except Exception as exc:  # pragma: no cover - CLI guard
        print(f"fixture export failed: {type(exc).__name__}: {exc}")
        return 1
    written = export_fixtures(settings, args.out)
    print(f"fixtures: {len(written)} files, {sum(written.values())} bytes, redacted fields: {redactions}")
    for name in sorted(written):
        print(f"  {name}.json ({written[name]} B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
