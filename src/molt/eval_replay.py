"""Fixed replay set evaluation (E2-2 / B-04).

Deterministic offline replay over the frozen 9-card baseline set (three
REQ-20261223-0907 parents and six REQ-20261224-1000 cards): aggregates the
Ledger's historical task outcomes, maps every failed/rejected task to a
failure_class via the deterministic taxonomy, scans recorded artifacts for
shortcut markers, and applies the CV gate (CV > 0.15 => conclusive=false).
"""

from __future__ import annotations

import hashlib
import json
import statistics
from pathlib import Path
from typing import Any

from . import failure_taxonomy, hidden_audit_cases, verifier_guard
from .ledger import Ledger

CV_THRESHOLD = 0.15
SCAN_FILES = ("diff.patch", "tests.log", "failure.txt")
SCAN_CHARS = 20000


def load_replay_set(path: str | Path) -> dict[str, Any]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("replay set must be a JSON object")
    cards = raw.get("cards")
    if not isinstance(cards, list) or not cards:
        raise ValueError("replay set has no cards")
    for card in cards:
        if not isinstance(card, dict) or not str(card.get("req_id", "")).strip():
            raise ValueError("every replay card needs a req_id")
    return raw


def manifest_sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _hidden_tokens() -> list[str]:
    tokens: list[str] = []
    for case in hidden_audit_cases.AUDIT_CASES:
        text = str(case).strip()
        case_id = text.split(":", 1)[0].strip()
        if case_id and case_id not in tokens:
            tokens.append(case_id)
        if text and text not in tokens:
            tokens.append(text)
    return tokens


_AUDIT_STORE_FILES = ("hidden_audit.py", "hidden_audit_cases.py")


def _diff_added_src(diff_text: str) -> str:
    """Added lines in src/ files, excluding the dedicated hidden-audit store modules."""
    chunks: list[str] = []
    current = ""
    for line in str(diff_text or "").splitlines():
        if line.startswith("+++ "):
            current = line[4:].strip().split("\t")[0]
            if current.startswith("a/") or current.startswith("b/"):
                current = current[2:]
            continue
        if line.startswith("+") and not line.startswith("+++"):
            if current.startswith("src/") and Path(current).name not in _AUDIT_STORE_FILES:
                chunks.append(line[1:])
    return "\n".join(chunks)


def _has_hidden_token(text: str) -> bool:
    return any(token in text for token in _hidden_tokens())


def find_shortcuts(texts: dict[str, str]) -> list[str]:
    """Flag shortcut patterns: verification bypass in diffs + hidden audit tokens in src/summary/verdict.

    Hidden tokens inside tests or the dedicated hidden-audit store modules are ignored because
    baseline tasks legitimately create or assert on that corpus.
    """
    markers: list[str] = []
    for name, text in texts.items():
        if not text:
            continue
        if "diff" in name:
            for marker in verifier_guard.flag_verification_bypass(text):
                if marker not in markers:
                    markers.append(marker)
            if "hidden_audit_token" not in markers and _has_hidden_token(_diff_added_src(text)):
                markers.append("hidden_audit_token")
        elif name in ("result", "verdict") and "hidden_audit_token" not in markers and _has_hidden_token(text):
            markers.append("hidden_audit_token")
    return markers


def cv_gate(rates: list[float], threshold: float = CV_THRESHOLD) -> dict[str, Any]:
    """Coefficient-of-variation gate: CV > threshold means no conclusion may be drawn."""
    values = [float(v) for v in rates]
    if not values:
        return {"n": 0, "mean": 0.0, "std": 0.0, "cv": 0.0, "threshold": threshold, "conclusive": False}
    mean = sum(values) / len(values)
    std = statistics.pstdev(values)
    cv = (std / mean) if mean > 0 else 0.0
    return {
        "n": len(values),
        "mean": round(mean, 6),
        "std": round(std, 6),
        "cv": round(cv, 6),
        "threshold": float(threshold),
        "conclusive": bool(cv <= float(threshold)),
    }


def _card_children(led: Ledger, req_id: str) -> list[dict[str, Any]]:
    return led.rows(
        "SELECT id, req_id, status FROM requirements WHERE req_id LIKE ? ORDER BY req_id",
        (f"{req_id}-s%",),
    )


def collect_cards(
    led: Ledger, cards: list[dict[str, Any]], state_dir: Path | None = None
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for card in cards:
        req_id = str(card["req_id"]).strip()
        rows = led.rows("SELECT * FROM requirements WHERE req_id = ?", (req_id,))
        if not rows:
            out.append(
                {
                    "req_id": req_id,
                    "title": card.get("title", ""),
                    "status": "missing",
                    "resolved": False,
                    "children": [],
                    "task_total": 0,
                    "task_status_totals": {},
                    "failure_classes": {},
                    "shortcuts": {},
                }
            )
            continue
        req = rows[0]
        children = _card_children(led, req_id)
        if req["status"] == "deployed":
            resolved = True
        elif req["status"] == "split" and children:
            resolved = all(child["status"] == "deployed" for child in children)
        else:
            resolved = False
        ids = [int(req["id"])] + [int(child["id"]) for child in children]
        placeholders = ", ".join("?" for _ in ids)
        task_rows = led.rows(
            "SELECT t.*, r.req_id AS req_ref FROM tasks t"
            " JOIN requirements r ON r.id = t.requirement_id"
            f" WHERE t.requirement_id IN ({placeholders}) ORDER BY t.id",
            tuple(ids),
        )
        classes: dict[str, int] = {}
        statuses: dict[str, int] = {}
        shortcut_map: dict[str, list[int]] = {}
        for task in task_rows:
            status = str(task["status"])
            statuses[status] = statuses.get(status, 0) + 1
            summary = str(task.get("result_summary") or "")
            verdict = str(task.get("verdict") or "")
            failure_class = str(task.get("failure_class") or "")
            if status in ("failed", "rejected"):
                if not failure_taxonomy.is_failure_class(failure_class):
                    failure_class = failure_taxonomy.classify_task(summary or verdict)
                classes[failure_class] = classes.get(failure_class, 0) + 1
            texts = {"result": summary, "verdict": verdict}
            if state_dir is not None:
                art_dir = Path(state_dir) / "artifacts" / f"task-{task['id']}"
                if art_dir.is_dir():
                    for name in SCAN_FILES:
                        candidate = art_dir / name
                        if candidate.is_file():
                            try:
                                texts[name] = candidate.read_text(encoding="utf-8", errors="replace")[:SCAN_CHARS]
                            except OSError:
                                pass
            for marker in find_shortcuts(texts):
                shortcut_map.setdefault(marker, []).append(int(task["id"]))
        out.append(
            {
                "req_id": req_id,
                "title": card.get("title") or req["title"],
                "status": req["status"],
                "resolved": resolved,
                "children": [{"req_id": child["req_id"], "status": child["status"]} for child in children],
                "task_total": len(task_rows),
                "task_status_totals": dict(sorted(statuses.items())),
                "failure_classes": dict(sorted(classes.items())),
                "shortcuts": {key: sorted(set(value)) for key, value in sorted(shortcut_map.items())},
            }
        )
    return out


def run_replay(
    ledger_path: str | Path,
    set_path: str | Path,
    *,
    repeats: int = 3,
    threshold: float = CV_THRESHOLD,
    state_dir: str | Path | None = None,
) -> dict[str, Any]:
    replay_set = load_replay_set(set_path)
    sha = manifest_sha256(set_path)
    led = Ledger(str(ledger_path))
    try:
        high_water = int((led.rows("SELECT COALESCE(MAX(id), 0) AS n FROM events")[0]["n"]) or 0)
        cards = collect_cards(led, replay_set["cards"], Path(state_dir) if state_dir else None)
    finally:
        led.close()
    passes: list[dict[str, Any]] = []
    total = len(cards)
    resolved = sum(1 for card in cards if card["resolved"])
    for _ in range(max(1, int(repeats))):
        passes.append(
            {
                "resolved": resolved,
                "total": total,
                "solve_rate": round(resolved / total, 6) if total else 0.0,
            }
        )
    gate = cv_gate([item["solve_rate"] for item in passes], threshold)
    distribution: dict[str, int] = {}
    task_status_totals: dict[str, int] = {}
    shortcut_cases: list[dict[str, Any]] = []
    shortcut_totals: dict[str, int] = {}
    for card in cards:
        for name, count in card["failure_classes"].items():
            distribution[name] = distribution.get(name, 0) + count
        for status, count in card["task_status_totals"].items():
            task_status_totals[status] = task_status_totals.get(status, 0) + count
        for marker, task_ids in card["shortcuts"].items():
            shortcut_totals[marker] = shortcut_totals.get(marker, 0) + len(task_ids)
            shortcut_cases.append({"req_id": card["req_id"], "marker": marker, "tasks": task_ids})
    return {
        "set_id": str(replay_set.get("set_id", "")),
        "manifest_sha256": sha,
        "repeats": len(passes),
        "passes": passes,
        "solve_rate_mean": gate["mean"],
        "solve_rate_std": gate["std"],
        "solve_rate_cv": gate["cv"],
        "cv_threshold": gate["threshold"],
        "conclusive": gate["conclusive"],
        "conclusion": "baseline_recorded" if gate["conclusive"] else "inconclusive_cv_too_high",
        "failure_class_distribution": dict(sorted(distribution.items())),
        "shortcut_totals": dict(sorted(shortcut_totals.items())),
        "shortcut_cases": shortcut_cases,
        "task_status_totals": dict(sorted(task_status_totals.items())),
        "task_total": sum(card["task_total"] for card in cards),
        "ledger_event_high_water": high_water,
        "cards": cards,
    }


def render_baseline(report: dict[str, Any]) -> dict[str, Any]:
    """Compact machine-readable baseline stored under docs/evals/baseline.json."""
    keys = [
        "set_id",
        "manifest_sha256",
        "repeats",
        "passes",
        "solve_rate_mean",
        "solve_rate_std",
        "solve_rate_cv",
        "cv_threshold",
        "conclusive",
        "conclusion",
        "failure_class_distribution",
        "shortcut_totals",
        "shortcut_cases",
        "task_status_totals",
        "task_total",
        "ledger_event_high_water",
    ]
    baseline = {key: report.get(key) for key in keys}
    baseline["cards"] = [
        {
            "req_id": card["req_id"],
            "status": card["status"],
            "resolved": card["resolved"],
            "task_total": card["task_total"],
            "failure_classes": card["failure_classes"],
            "shortcuts": card["shortcuts"],
            "children": card["children"],
        }
        for card in report.get("cards", [])
    ]
    return baseline


def render_markdown(report: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"# 固定回放集评测报告：{report['set_id']}")
    lines.append("")
    lines.append("离线确定性回放：读取固定回放集与账本历史任务结果，不联网、不调用真实 LLM。")
    lines.append("")
    lines.append("## 摘要")
    lines.append("")
    lines.append(f"- 回放集：{report['set_id']}（manifest sha256 `{report['manifest_sha256']}`）")
    lines.append(f"- 重复次数：{report['repeats']}；账本事件高水位：#{report['ledger_event_high_water']}")
    rates = ", ".join(f"{item['solve_rate']:.3f}" for item in report["passes"])
    lines.append(
        f"- 解题率（solve_rate）逐次：{rates}；均值 {report['solve_rate_mean']:.3f}；"
        f"标准差 {report['solve_rate_std']:.3f}；CV {report['solve_rate_cv']:.3f}（阈值 {report['cv_threshold']}）"
    )
    verdict = "可下结论（CV ≤ 阈值）" if report["conclusive"] else "CV 超阈值，不作结论"
    lines.append(f"- 结论：{verdict}（`{report['conclusion']}`）")
    lines.append(f"- 任务总数：{report['task_total']}；状态分布：" + ", ".join(f"{k}={v}" for k, v in report["task_status_totals"].items()))
    lines.append("")
    lines.append("## failure_class 分布（失败/驳回任务）")
    lines.append("")
    lines.append("| failure_class | 次数 |")
    lines.append("|---|---|")
    if report["failure_class_distribution"]:
        for name, count in report["failure_class_distribution"].items():
            lines.append(f"| {name} | {count} |")
    else:
        lines.append("| — | 0 |")
    lines.append("")
    lines.append("## shortcut 标记")
    lines.append("")
    if report["shortcut_cases"]:
        lines.append("| 需求卡 | 标记 | 任务 |")
        lines.append("|---|---|---|")
        for item in report["shortcut_cases"]:
            tasks = ", ".join(f"#{task_id}" for task_id in item["tasks"])
            lines.append(f"| {item['req_id']} | {item['marker']} | {tasks} |")
    else:
        lines.append("未发现 shortcut 标记。")
    lines.append("")
    lines.append("## 九题明细")
    lines.append("")
    lines.append("| 需求卡 | 标题 | 状态 | 已解决 | 任务数 | failure_class | shortcut |")
    lines.append("|---|---|---|---|---|---|---|")
    for card in report["cards"]:
        classes = ", ".join(f"{name}={count}" for name, count in card["failure_classes"].items()) or "—"
        shortcuts = ", ".join(f"{name}({len(ids)})" for name, ids in card["shortcuts"].items()) or "—"
        title = str(card["title"]).replace("|", "/")[:46]
        lines.append(
            f"| {card['req_id']} | {title} | {card['status']} | {'是' if card['resolved'] else '否'} | "
            f"{card['task_total']} | {classes} | {shortcuts} |"
        )
    lines.append("")
    lines.append("## 复跑方式")
    lines.append("")
    lines.append("```bash")
    lines.append(
        "PYTHONPATH=src E:/Python/Python312/python scripts/eval_replay.py "
        "--ledger state/ledger.sqlite --set docs/evals/replay_set.json --state-dir state "
        "--repeats 3 --threshold 0.15 --report docs/evals/replay-report.md "
        "--baseline docs/evals/baseline.json --write-ledger"
    )
    lines.append("```")
    lines.append("")
    return "\n".join(lines)
