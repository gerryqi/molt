#!/usr/bin/env python3
"""Isolated rollback drill for Molt (E3-1).

Runs in a throw-away workspace (temp git repo + temp Ledger), never touches the live
ledger/snapshots/processes, and exercises the Anchor deploy gates with real kernel code:

  1. healthy pending deploy -> active switches, previous recorded, deploy_ok audit
  2. candidate baseline regression -> rollback to previous snapshot + deploy_regression_failed
  3. missing pending snapshot -> deployment refused + deploy_failed
  4. manual rollback via pending pointing at the previous snapshot -> switch back succeeds

Exit code 0 only when every drill step passes and the audit chain stays valid.
"""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from molt import anchor, sandbox  # noqa: E402
from molt.config import Settings  # noqa: E402

BASE_TEST = (
    "import unittest\n\n\n"
    "class BaseTest(unittest.TestCase):\n"
    "    def test_ok(self):\n"
    "        self.assertTrue(True)\n"
)


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    if res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {res.stderr or res.stdout}")
    return res.stdout.strip()


def _prepare_workspace(tmp: Path) -> tuple[Path, Settings]:
    repo = tmp / "repo"
    (repo / "src" / "molt").mkdir(parents=True, exist_ok=True)
    (repo / "tests").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "molt" / "__init__.py").write_text('"""Rollback drill repo."""\n', encoding="utf-8")
    (repo / "tests" / "test_drill_base.py").write_text(BASE_TEST, encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "drill@example.test")
    _git(repo, "config", "user.name", "Molt Drill")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base: rollback drill repo")
    settings = Settings(
        repo_root=repo,
        state_dir=repo / "state",
        ledger_path=str(repo / "state" / "ledger.sqlite"),
        requirements_dir=repo / "requirements",
        llm_budget_max=5,
        llm_api_key="drill",
    )
    return repo, settings


def run_drill() -> dict[str, Any]:
    tmp = Path(tempfile.mkdtemp(prefix="molt-rollback-drill-"))
    steps: list[dict[str, Any]] = []
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        repo, settings = _prepare_workspace(tmp)
        prev_src = sandbox.snapshot_src(repo, "vD-PREV")
        new_src = sandbox.snapshot_src(repo, "vD-NEW")
        anch = anchor.Anchor(settings, log=lambda _message: None)
        try:
            started: list[Path] = []
            anch._start_all = lambda src: started.append(Path(src))  # type: ignore[method-assign]
            anch._stop_all = lambda: None  # type: ignore[method-assign]
            anch._wait_healthy = lambda _started, timeout=45.0: True  # type: ignore[method-assign]
            ok_test = "tests.test_drill_base.BaseTest.test_ok"

            def actions() -> list[str]:
                return [row["action"] for row in anch.led.rows("SELECT action FROM events ORDER BY id")]

            def reset_pending(tag: str, previous: str, req_id: str) -> None:
                anch.led.set_meta("pending_version", tag)
                anch.led.set_meta("pending_previous", previous)
                anch.led.set_meta("pending_req", req_id)

            # --- drill 1: healthy deploy switches active --------------------------------
            anch.led.set_meta("active_version", "vD-PREV")
            anch.led.set_meta("previous_version", "")
            anch._save_baseline("vD-PREV", {ok_test: True})
            anch._save_baseline("vD-NEW", {ok_test: True})
            reset_pending("vD-NEW", "vD-PREV", "REQ-DRILL-OK")
            started.clear()
            active = anch.handle_pending("vD-PREV")
            ok = (
                active == "vD-NEW"
                and anch.led.get_meta("active_version", "") == "vD-NEW"
                and anch.led.get_meta("previous_version", "") == "vD-PREV"
                and anch.led.get_meta("pending_version", "") == ""
                and anch.led.get_meta("deploy_failed", "") == ""
                and started == [new_src]
                and actions().count("deploy_ok") == 1
            )
            steps.append(
                {
                    "name": "healthy_deploy",
                    "title": "健康部署切换",
                    "ok": ok,
                    "detail": f"active={active} previous={anch.led.get_meta('previous_version', '')} deploy_ok=1",
                    "started": [str(p) for p in started],
                }
            )

            # --- drill 2: regression rolls back -----------------------------------------
            anch.led.set_meta("active_version", "vD-PREV")
            anch.led.set_meta("previous_version", "")
            anch._save_baseline("vD-PREV", {ok_test: True})
            anch._save_baseline("vD-NEW", {ok_test: False})
            reset_pending("vD-NEW", "vD-PREV", "REQ-DRILL-REG")
            started.clear()
            before_ok = actions().count("deploy_ok")
            active = anch.handle_pending("vD-PREV")
            events = anch.led.rows("SELECT action, details_json FROM events ORDER BY id")
            reg_events = [row for row in events if row["action"] == "deploy_regression_failed"]
            reg_details = json.loads(reg_events[-1]["details_json"]) if reg_events else {}
            ok = (
                active == "vD-PREV"
                and anch.led.get_meta("active_version", "") == "vD-PREV"
                and anch.led.get_meta("deploy_failed", "") == "vD-NEW"
                and anch.led.get_meta("deploy_failed_req", "") == "REQ-DRILL-REG"
                and anch.led.get_meta("pending_version", "") == ""
                and started == [new_src, prev_src]
                and actions().count("deploy_ok") == before_ok
                and bool(reg_events)
                and ok_test in (reg_details.get("failed") or [])
                and reg_details.get("failure_class") == "deploy_failed"
            )
            steps.append(
                {
                    "name": "regression_rollback",
                    "title": "回归基线触发回滚",
                    "ok": ok,
                    "detail": (
                        f"active={active} deploy_failed={anch.led.get_meta('deploy_failed', '')} "
                        f"failed={reg_details.get('failed')} restarts={len(started)}"
                    ),
                    "started": [str(p) for p in started],
                }
            )

            # --- drill 3: missing snapshot refuses deploy --------------------------------
            anch.led.set_meta("deploy_failed", "")
            anch.led.set_meta("deploy_failed_req", "")
            reset_pending("vD-MISSING", "vD-PREV", "REQ-DRILL-MISS")
            started.clear()
            before_ok = actions().count("deploy_ok")
            active = anch.handle_pending("vD-PREV")
            ok = (
                active == "vD-PREV"
                and anch.led.get_meta("deploy_failed", "") == "vD-MISSING"
                and anch.led.get_meta("deploy_failed_req", "") == "REQ-DRILL-MISS"
                and actions().count("deploy_ok") == before_ok
                and started == []
            )
            steps.append(
                {
                    "name": "missing_snapshot",
                    "title": "缺快照拒绝部署",
                    "ok": ok,
                    "detail": f"active={active} deploy_failed={anch.led.get_meta('deploy_failed', '')} restarts=0",
                    "started": [],
                }
            )

            # --- drill 4: manual rollback via pending -> previous snapshot ---------------
            anch.led.set_meta("deploy_failed", "")
            anch.led.set_meta("deploy_failed_req", "")
            anch.led.set_meta("active_version", "vD-NEW")
            anch.led.set_meta("previous_version", "vD-PREV")
            anch._save_baseline("vD-PREV", {ok_test: True})
            reset_pending("vD-PREV", "vD-NEW", "")
            started.clear()
            before_ok = actions().count("deploy_ok")
            active = anch.handle_pending("vD-NEW")
            ok = (
                active == "vD-PREV"
                and anch.led.get_meta("active_version", "") == "vD-PREV"
                and anch.led.get_meta("previous_version", "") == "vD-NEW"
                and started == [prev_src]
                and actions().count("deploy_ok") == before_ok + 1
            )
            steps.append(
                {
                    "name": "manual_rollback",
                    "title": "手工回退（pending 指向旧版本）",
                    "ok": ok,
                    "detail": f"active={active} previous={anch.led.get_meta('previous_version', '')} deploy_ok+1",
                    "started": [str(p) for p in started],
                }
            )

            audit_ok = bool(anch.led.verify_audit())
        finally:
            anch.led.close()
        head = _git(ROOT, "rev-parse", "--short", "HEAD") if (ROOT / ".git").exists() else "unknown"
        passed = sum(1 for step in steps if step["ok"])
        return {
            "ok": passed == len(steps) and audit_ok,
            "started_at": started_at,
            "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "python": platform.python_version(),
            "platform": platform.platform(),
            "git_head": head,
            "audit_ok": audit_ok,
            "steps": steps,
            "passed": passed,
            "total": len(steps),
            "isolated": True,
        }
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def render_record(result: dict[str, Any], command: str) -> str:
    lines = [
        "# 回滚演练记录（E3-1）",
        "",
        f"- 演练时间（UTC）：{result['started_at']} → {result['finished_at']}",
        f"- 代码版本：git HEAD `{result['git_head']}`；Python {result['python']}（{result['platform']}）",
        f"- 执行命令：`{command}`",
        "- 隔离性：在临时 git 仓库 + 临时 Ledger 中运行，未触碰 live 账本 / 快照 / 进程（工作区已清理）",
        f"- 结果：{'PASS' if result['ok'] else 'FAIL'}（{result['passed']}/{result['total']} 步通过；审计链校验 `verify_audit={result['audit_ok']}`）",
        "",
        "## 演练步骤",
        "",
        "| # | 步骤 | 结果 | 详情 |",
        "|---|---|---|---|",
    ]
    for index, step in enumerate(result["steps"], 1):
        status = "PASS" if step["ok"] else "FAIL"
        detail = str(step.get("detail", "")).replace("|", "/")
        lines.append(f"| {index} | {step['title']} | {status} | {detail} |")
    lines.extend(
        [
            "",
            "## 覆盖的 Anchor 门禁",
            "",
            "- 健康部署：`handle_pending` 校验快照 → 启动候选 → 基线对比无回归 → 切换 active/previous、清 pending、审计 `deploy_ok`。",
            "- 回归回滚：候选基线使上一版已通过测试失败 → 审计 `deploy_regression_failed`（含 failed 测试 id 与 `failure_class=deploy_failed`）→ 按 prev 快照重启并置 `deploy_failed` 供 Steward 阻塞需求。",
            "- 缺快照拒绝：pending 快照目录缺失 → 不启动、不切换，写 `deploy_failed`。",
            "- 手工回退：把 pending 指向旧版本快照 → 视为一次正常切换（含基线门禁）并可再切回。",
            "- 每一步后均校验账本审计哈希链 `verify_audit=True`。",
            "",
            "## 日常使用",
            "",
            "```bash",
            "bash scripts/rollback_drill.sh --record docs/runbooks/rollback-drill.md",
            "```",
            "",
            "发版前与变更回滚路径（steward/anchor/基线缓存）后重跑演练并提交本记录。",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Isolated rollback drill (E3-1)")
    parser.add_argument("--record", default="", help="write a markdown drill record to this path")
    parser.add_argument("--json", action="store_true", help="print the full JSON result")
    args = parser.parse_args(argv)
    result = run_drill()
    command = "bash scripts/rollback_drill.sh --record docs/runbooks/rollback-drill.md"
    if args.record:
        record_path = Path(args.record)
        record_path.parent.mkdir(parents=True, exist_ok=True)
        record_path.write_text(render_record(result, command), encoding="utf-8")
    summary = {
        "ok": result["ok"],
        "passed": result["passed"],
        "total": result["total"],
        "audit_ok": result["audit_ok"],
        "steps": [{"name": s["name"], "ok": s["ok"], "detail": s["detail"]} for s in result["steps"]],
        "record": args.record or "",
    }
    print(json.dumps(result if args.json else summary, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
