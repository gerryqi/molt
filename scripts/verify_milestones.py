#!/usr/bin/env python3
"""Verify docs/MILESTONES.md matches the live Ledger and required structure (B-09).

Checks:
  * required sections 0..5 and the P0..P6 overview rows exist;
  * requirements / tasks / knowledge counts in §0 equal the Ledger;
  * active version and `PRAGMA user_version` in §0 equal the Ledger, and verify_audit is True.

Usage: python scripts/verify_milestones.py [--milestones docs/MILESTONES.md] [--ledger state/ledger.sqlite] [--json]
Exit code 0 = consistent; 1 = mismatch list printed.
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

from molt.ledger import Ledger  # noqa: E402

REQUIRED_SECTIONS = ("## 0.", "## 1.", "## 2.", "## 3.", "## 4.", "## 5.")
REQ_LINE_RE = re.compile(r"需求：(\d+) deployed / (\d+) split / (\d+) blocked")
TASKS_LINE_RE = re.compile(r"任务：(\d+) merged / (\d+) rejected / (\d+) failed / (\d+) superseded")
ACTIVE_RE = re.compile(r"active version：`([^`]+)`")
SCHEMA_RE = re.compile(r"`PRAGMA user_version = (\d+)`")
KNOWLEDGE_RE = re.compile(r"知识：(\d+) 条")
AUDIT_TRUE_RE = re.compile(r"`verify_audit = True`|verify_audit = True")


def _counts(led: Ledger, table: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for row in led.rows(f"SELECT status, COUNT(*) AS n FROM {table} GROUP BY status"):
        out[str(row["status"])] = int(row["n"])
    return out


def check(milestones_path: Path, ledger_path: Path, *, skip_counts: bool = False) -> dict[str, Any]:
    problems: list[str] = []
    if not milestones_path.is_file():
        return {"ok": False, "problems": [f"milestones file missing: {milestones_path}"]}
    text = milestones_path.read_text(encoding="utf-8")
    for section in REQUIRED_SECTIONS:
        if section not in text:
            problems.append(f"missing section {section}")
    for index in range(7):
        if not re.search(rf"^\| P{index} \|", text, flags=re.MULTILINE):
            problems.append(f"missing overview row | P{index} |")
    led = Ledger(str(ledger_path))
    try:
        req_counts = _counts(led, "requirements")
        task_counts = _counts(led, "tasks")
        knowledge = int(led.rows("SELECT COUNT(*) AS n FROM knowledge")[0]["n"] or 0)
        active = led.get_meta("active_version", "")
        schema = int(led.conn.execute("PRAGMA user_version").fetchone()[0] or 0)
        audit_ok = bool(led.verify_audit())
    finally:
        led.close()

    req_match = REQ_LINE_RE.search(text)
    if not req_match:
        problems.append("missing §0 requirements line (需求：N deployed / N split / N blocked)")
    elif skip_counts:
        pass
    else:
        stated = {"deployed": int(req_match.group(1)), "split": int(req_match.group(2)), "blocked": int(req_match.group(3))}
        actual = {key: req_counts.get(key, 0) for key in stated}
        if stated != actual:
            problems.append(f"requirements mismatch: doc={stated} ledger={actual} (all={req_counts})")

    task_match = TASKS_LINE_RE.search(text)
    if not task_match:
        problems.append("missing §0 tasks line (任务：N merged / N rejected / N failed / N superseded)")
    elif skip_counts:
        pass
    else:
        stated = {
            "merged": int(task_match.group(1)),
            "rejected": int(task_match.group(2)),
            "failed": int(task_match.group(3)),
            "superseded": int(task_match.group(4)),
        }
        actual = {key: task_counts.get(key, 0) for key in stated}
        if stated != actual:
            problems.append(f"tasks mismatch: doc={stated} ledger={actual} (all={task_counts})")

    knowledge_match = KNOWLEDGE_RE.search(text)
    if not knowledge_match:
        problems.append("missing §0 knowledge count (知识：N 条)")
    elif skip_counts:
        pass
    elif int(knowledge_match.group(1)) != knowledge:
        problems.append(f"knowledge mismatch: doc={int(knowledge_match.group(1))} ledger={knowledge}")

    active_match = ACTIVE_RE.search(text)
    if not active_match:
        problems.append("missing §0 active version line")
    elif skip_counts:
        pass
    elif active_match.group(1).strip() != active:
        problems.append(f"active version mismatch: doc={active_match.group(1)!r} ledger={active!r}")

    schema_match = SCHEMA_RE.search(text)
    if not schema_match:
        problems.append("missing §0 schema line (`PRAGMA user_version = N`)")
    elif int(schema_match.group(1)) != schema:
        problems.append(f"schema version mismatch: doc={schema_match.group(1)} ledger={schema}")

    if audit_ok and not AUDIT_TRUE_RE.search(text):
        problems.append("§0 must record `verify_audit = True` while the ledger audit chain is valid")
    if not audit_ok:
        problems.append("ledger verify_audit is False")

    return {
        "ok": not problems,
        "problems": problems,
        "skip_counts": bool(skip_counts),
        "doc": str(milestones_path),
        "ledger": str(ledger_path),
        "ledger_counts": {"requirements": req_counts, "tasks": task_counts, "knowledge": knowledge},
        "active_version": active,
        "schema_version": schema,
        "audit_ok": audit_ok,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify MILESTONES.md against the Ledger (B-09)")
    parser.add_argument("--milestones", default=str(ROOT / "docs" / "MILESTONES.md"))
    parser.add_argument("--ledger", default=str(ROOT / "state" / "ledger.sqlite"))
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--skip-counts",
        action="store_true",
        help="skip the §0 numbers-vs-ledger comparisons (for a demo/sandbox ledger, not the production one)",
    )
    args = parser.parse_args(argv)
    result = check(Path(args.milestones), Path(args.ledger), skip_counts=args.skip_counts)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        if result["ok"]:
            print(
                "milestones: OK "
                f"(req={result['ledger_counts']['requirements']} tasks={result['ledger_counts']['tasks']} "
                f"knowledge={result['ledger_counts']['knowledge']} schema={result['schema_version']} "
                f"active={result['active_version']})"
            )
        else:
            print("milestones: FAILED")
            for problem in result["problems"]:
                print(f"- {problem}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
