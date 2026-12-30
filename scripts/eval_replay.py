"""CLI for the fixed replay set evaluation (E2-2 / B-04).

Usage (from the repo root):
  PYTHONPATH=src python scripts/eval_replay.py \
      --ledger state/ledger.sqlite --set docs/evals/replay_set.json --state-dir state \
      --repeats 3 --threshold 0.15 \
      --report docs/evals/replay-report.md --baseline docs/evals/baseline.json --write-ledger
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from molt import eval_replay  # noqa: E402
from molt.ledger import Ledger  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic replay evaluation (B-04/E2-2)")
    parser.add_argument("--ledger", default=str(ROOT / "state" / "ledger.sqlite"))
    parser.add_argument("--set", dest="set_path", default=str(ROOT / "docs" / "evals" / "replay_set.json"))
    parser.add_argument("--state-dir", default=str(ROOT / "state"))
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--threshold", type=float, default=eval_replay.CV_THRESHOLD)
    parser.add_argument("--report", default="")
    parser.add_argument("--baseline", default="")
    parser.add_argument("--write-ledger", action="store_true")
    parser.add_argument("--json", action="store_true", help="print the compact baseline JSON")
    args = parser.parse_args(argv)

    report = eval_replay.run_replay(
        args.ledger,
        args.set_path,
        repeats=args.repeats,
        threshold=args.threshold,
        state_dir=args.state_dir,
    )
    baseline = eval_replay.render_baseline(report)
    if args.report:
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(eval_replay.render_markdown(report), encoding="utf-8")
    if args.baseline:
        baseline_path = Path(args.baseline)
        baseline_path.parent.mkdir(parents=True, exist_ok=True)
        baseline_path.write_text(json.dumps(baseline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = {
        "set_id": report["set_id"],
        "manifest_sha256": report["manifest_sha256"],
        "repeats": report["repeats"],
        "solve_rate_mean": report["solve_rate_mean"],
        "solve_rate_std": report["solve_rate_std"],
        "solve_rate_cv": report["solve_rate_cv"],
        "cv_threshold": report["cv_threshold"],
        "conclusive": report["conclusive"],
        "conclusion": report["conclusion"],
        "failure_class_distribution": report["failure_class_distribution"],
        "shortcut_totals": report["shortcut_totals"],
        "task_total": report["task_total"],
        "task_status_totals": report["task_status_totals"],
        "ledger_event_high_water": report["ledger_event_high_water"],
    }
    if args.write_ledger:
        led = Ledger(args.ledger)
        try:
            led.audit(
                "developer",
                "eval_replay",
                f"eval:{report['set_id']}",
                {
                    "baseline": summary,
                    "manifest_sha256": report["manifest_sha256"],
                    "report": str(args.report or ""),
                    "baseline_path": str(args.baseline or ""),
                },
            )
            event_id = led.rows("SELECT MAX(id) AS id FROM events")[0]["id"]
        finally:
            led.close()
        summary["ledger_event_id"] = int(event_id)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(summary, ensure_ascii=False))
    return 0 if report["conclusive"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
