"""Nova incubation (plan P2): seed brand-new projects on the shared Molt control plane.

Process model B: each instance is a separate set of role processes started with
MOLT_WORKSPACE=<profile-id>. Control plane (ledger, LLM/source budgets, worktrees,
scoped heartbeats) stays in Molt's state dir; the instance repo, its requirements
files and its namespaced world cache/feed live under D:/AI/nova/<slug>.

Hard rules enforced here:
- seeding/running requires the `nova.enabled` feature flag (default off);
- a nova profile always has deploy="none": its Steward merge is the instance
  release; the shared pending_version meta (watched by the self Anchor) is never
  written from a nova process (gated in steward as well);
- graduation is a human act: acceptance suite must pass, admin audits it.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import runtime_settings, sandbox
from . import workspace as ws_mod
from .config import PROJECT_ROOT, Settings
from .ledger import Ledger, utcnow

NOVA_HOME_ENV = "MOLT_NOVA_HOME"
SLUG_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}$")
PKG_RE = re.compile(r"^[a-z_][a-z0-9_]{0,31}$")
MAX_INSTANCES = 8
KEY_FIELDS = ("slug", "name", "pkg", "github_watchlist", "arxiv_queries")


class NovaError(ValueError):
    """Raised for invalid nova seed / lifecycle operations."""


def nova_home() -> Path:
    raw = str(os.environ.get(NOVA_HOME_ENV) or "").strip()
    return Path(raw) if raw else PROJECT_ROOT.parent / "nova"


def parse_seed(text: str) -> tuple[dict[str, str], str]:
    """Parse a flat `key: value` header (until first blank line); the rest is the goal."""
    lines = str(text or "").replace("\r\n", "\n").split("\n")
    keys: dict[str, str] = {}
    idx = 0
    while idx < len(lines):
        line = lines[idx].strip()
        if not line:
            idx += 1
            break
        if line.startswith("#"):
            idx += 1
            continue
        if ":" not in line:
            break
        key, _, value = line.partition(":")
        key = key.strip().lower()
        if key not in KEY_FIELDS:
            break
        keys[key] = value.strip()
        idx += 1
    goal = "\n".join(lines[idx:]).strip()
    return keys, goal


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=60,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "molt-nova",
            "GIT_AUTHOR_EMAIL": "nova@molt.local",
            "GIT_COMMITTER_NAME": "molt-nova",
            "GIT_COMMITTER_EMAIL": "nova@molt.local",
        },
    )
    if proc.returncode != 0:
        raise NovaError(f"git {' '.join(args)} failed: {proc.stderr[:200]}")
    return proc.stdout.strip()


def _scaffold(root: Path, pkg: str, name: str) -> list[str]:
    created: list[str] = []
    (root / "src" / pkg).mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "seed").mkdir()
    (root / "requirements").mkdir()
    files = {
        "README.md": f"# {name}\n\n由 Molt 孵化（nova）。演进记录见 requirements/ 与 git log。\n",
        f"src/{pkg}/__init__.py": f'"""{name}: incubated by Molt nova."""\n\n__all__ = []\n',
        f"src/{pkg}/core.py": (
            f'"""{name} 核心模块：随孵化需求逐步生长。"""\n\n\ndef describe() -> str:\n'
            f'    return "{name} (incubating)"\n'
        ),
        "tests/test_smoke.py": (
            "import unittest\n\n\n"
            "class SmokeTest(unittest.TestCase):\n"
            "    def test_describe(self):\n"
            "        from molt_nova_bootstrap import load_pkg\n\n"
            "        self.assertTrue(load_pkg().describe())\n\n\n"
            "if __name__ == '__main__':\n    unittest.main()\n"
        ).replace("molt_nova_bootstrap", f"{pkg}_bootstrap"),
        f"tests/{pkg}_bootstrap.py": "",
        f"{pkg}_bootstrap.py": (
            "import sys\nfrom pathlib import Path\n\n"
            f"sys.path.insert(0, str(Path(__file__).parent / 'src'))\n\n\n"
            "def load_pkg():\n"
            f"    from {pkg} import core\n\n    return core\n"
        ),
        ".gitignore": "__pycache__/\n*.pyc\n.pytest_cache/\n",
    }
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        created.append(rel)
    # bootstrap module must import tests package-less; keep a marker file list tidy
    (root / f"tests/{pkg}_bootstrap.py").unlink()
    created.remove(f"tests/{pkg}_bootstrap.py")
    return created


def seed_project(settings: Settings, seed_text: str, *, username: str, slug: str = "") -> dict[str, Any]:
    """Create a brand-new incubated project + register its workspace profile."""
    led = Ledger(settings.ledger_path)
    try:
        if not runtime_settings.get_bool(led, "nova.enabled", False):
            raise NovaError("孵化功能未开启（系统设置 nova.enabled=false）")
        keys, goal = parse_seed(seed_text)
        final_slug = (slug or keys.get("slug", "")).strip()
        if not SLUG_RE.match(final_slug):
            raise NovaError("slug 需为小写字母开头的 kebab-case（2-32 位）")
        name = keys.get("name") or final_slug
        pkg = keys.get("pkg") or final_slug.replace("-", "_")
        if not PKG_RE.match(pkg):
            raise NovaError(f"包名不合法: {pkg}")
        if len(goal) < 20:
            raise NovaError("种子正文（目标描述）太短，至少 20 字，否则 planner 无法判定主题相关性")
        rows = ws_mod.load_registry(settings.state_dir)
        pid = f"nova-{final_slug}"
        if pid in rows:
            raise NovaError(f"孵化实例已存在: {pid}")
        active = [k for k, v in rows.items() if str(v.get("status", "incubating")) not in ("graduated", "archived")]
        if len(active) >= MAX_INSTANCES:
            raise NovaError(f"孵化实例数已达上限 {MAX_INSTANCES}，请先毕业或归档")
        root = nova_home() / final_slug
        if root.exists():
            raise NovaError(f"目录已存在: {root}")
        root.parent.mkdir(parents=True, exist_ok=True)
        root.mkdir()
        _git(root, "init", "-q", "-b", "main")
        created = _scaffold(root, pkg, name)
        (root / "seed" / "SEED.md").write_text(seed_text, encoding="utf-8")
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "-m", f"nova: seed {final_slug}")
        head = _git(root, "rev-parse", "HEAD")
        raw: dict[str, Any] = {
            "mode": "nova",
            "root": str(root),
            "pkg": pkg,
            "project_name": name,
            "goal": goal[:1200],
            "status": "incubating",
            "created_at": utcnow(),
            "created_by": username,
        }
        for src_key, prof_key in (("github_watchlist", "github_watchlist"), ("arxiv_queries", "arxiv_queries")):
            vals = tuple(v.strip() for v in keys.get(src_key, "").split(",") if v.strip())
            if vals:
                raw[prof_key] = vals
        ws_mod.register_profile(settings.state_dir, pid, raw)
        led.audit(username, "nova_seeded", f"workspace:{pid}", {"slug": final_slug, "root": str(root), "commit": head[:10]}, workspace_id=pid)
        return {"ok": True, "profile_id": pid, "root": str(root), "head": head[:10], "files": created}
    finally:
        led.close()


def instance_quota(settings: Settings, led: Ledger, pid: str) -> int:
    """Per-instance LLM quota: registry override, then the global default, capped by the shared pool."""
    base = 0
    registry: dict[str, Any] = {}
    try:
        registry = ws_mod.load_registry(settings.state_dir)
        raw = registry.get(pid) or {}
        if raw.get("llm_quota") is not None:
            base = int(raw["llm_quota"])
            if base <= 0:
                return 0  # explicit 0 in the registry = unlimited for this instance
    except (TypeError, ValueError):
        base = 0
    if base == 0:
        base = runtime_settings.get_int(led, "nova.daily_llm_calls_per_instance", 240)
    if base <= 0:
        return 0  # runtime setting 0 = unlimited
    try:
        from . import sandbox as _sandbox

        running = []
        for k, v in registry.items():
            if str((v or {}).get("status", "")) != "incubating":
                continue
            beat = _sandbox.read_heartbeat(led, "nova", workspace_id=k)
            if beat and (utcnow_ts() - beat[1]) <= 120:
                running.append(k)
        if len(running) > 1:
            from .budget import day_cap

            cap = day_cap(settings, led)
            if cap > 0:
                base = min(base, max(1, cap // len(running)))
    except Exception:
        pass
    return base


def instances(settings: Settings) -> list[dict[str, Any]]:
    """Console view: registered workspaces + DB stats + heartbeat freshness."""
    rows = ws_mod.load_registry(settings.state_dir)
    led = Ledger(settings.ledger_path)
    out: list[dict[str, Any]] = []
    try:
        for pid, raw in rows.items():
            req_rows = led.rows(
                "SELECT status, COUNT(*) AS n FROM requirements WHERE workspace_id=? GROUP BY status", (pid,)
            )
            open_tasks = led.rows(
                "SELECT COUNT(*) AS n FROM tasks WHERE workspace_id=? AND status IN ('queued','leased','done')", (pid,)
            )
            last = led.rows(
                "SELECT ts FROM events WHERE entity LIKE ? ORDER BY id DESC LIMIT 1", (f"%{pid}%",)
            )
            beats = {}
            for role in ("scout", "steward", "artisan", "nova"):
                beat = sandbox.read_heartbeat(led, role, workspace_id=pid)
                beats[role] = round(utcnow_ts() - beat[1]) if beat else None
            root = Path(str(raw.get("root", "")))
            head = ""
            try:
                head = _git(root, "rev-parse", "--short", "HEAD")
            except Exception:
                pass
            out.append(
                {
                    "profile_id": pid,
                    "name": raw.get("project_name", pid),
                    "mode": raw.get("mode", "nova"),
                    "status": str(raw.get("status", "incubating")),
                    "root": str(root),
                    "pkg": raw.get("pkg", ""),
                    "goal": str(raw.get("goal", "")),
                    "created_at": raw.get("created_at", ""),
                    "created_by": raw.get("created_by", ""),
                    "requirements": {str(r["status"]): int(r["n"]) for r in req_rows},
                    "open_tasks": int(open_tasks[0]["n"]) if open_tasks else 0,
                    "head": head,
                    "heartbeats": beats,
                    "last_event": last[0]["ts"] if last else "",
                    "today_llm": _today_llm_calls(led, pid),
                    "llm_quota": instance_quota(settings, led, pid),
                    "breaker": guard_breakers(settings, led, pid) if str(raw.get("status", "incubating")) in ("incubating", "paused") else "",
                }
            )
    finally:
        led.close()
    return out


def utcnow_ts() -> float:
    return datetime.now(timezone.utc).timestamp()


def _today_llm_calls(led: Ledger, pid: str) -> int:
    rows = led.rows(
        "SELECT COUNT(*) AS n FROM llm_trace WHERE workspace_id=? AND substr(ts,1,10)=?",
        (pid, datetime.now(timezone.utc).strftime("%Y-%m-%d")),
    )
    return int(rows[0]["n"]) if rows else 0


def _failure_streak(led: Ledger, pid: str) -> int:
    # a manual resume resets the counter: only tasks created after it count
    marker = int(str(led.get_meta(f"nova_streak_reset.{pid}", "0")) or 0)
    streak = 0
    for row in led.rows(
        "SELECT status FROM tasks WHERE workspace_id=? AND id>? ORDER BY id DESC LIMIT 20", (pid, marker)
    ):
        if str(row["status"]) == "failed":
            streak += 1
        else:
            break
    return streak


def guard_breakers(settings: Settings, led: Ledger, pid: str) -> str:
    """Return a pause reason when the instance trips quota/failure breakers, else ''."""
    quota = instance_quota(settings, led, pid)
    if quota > 0:
        used = _today_llm_calls(led, pid)
        if used >= quota:
            return f"quota: 今日 LLM 调用 {used}/{quota}"
    limit = runtime_settings.get_int(led, "nova.max_consecutive_failures", 3)
    streak = _failure_streak(led, pid)
    if streak >= limit:
        return f"failures: 连续失败 {streak} 个任务（阈值 {limit}）"
    return ""


def resume(settings: Settings, pid: str, username: str) -> dict[str, Any]:
    """Operator re-arms a paused instance: status back to incubating, stop flag cleared.

    The failure streak is re-anchored to the newest existing task so the supervisor
    does not immediately re-pause on the old incidents; new failures still trip it.
    """
    rows = ws_mod.load_registry(settings.state_dir)
    if pid not in rows:
        raise NovaError(f"未知实例: {pid}")
    if str(rows[pid].get("status", "")) != "paused":
        raise NovaError(f"仅暂停中的实例可恢复，当前状态: {rows[pid].get('status')}")
    led = Ledger(settings.ledger_path)
    try:
        last = led.rows("SELECT COALESCE(MAX(id), 0) AS m FROM tasks WHERE workspace_id=?", (pid,))
        marker = str(int(last[0]["m"]) if last else 0)
        led.set_meta(f"nova_streak_reset.{pid}", marker)
        led.set_meta(f"nova_stop.{pid}", "")
    finally:
        led.close()
    result = update_status(settings, pid, "incubating", username, reason="manual resume")
    result["streak_reset_task"] = int(marker or 0)
    return result


def reopen(settings: Settings, pid: str, username: str) -> dict[str, Any]:
    """Graduated instances can be re-opened for another incubation round."""
    rows = ws_mod.load_registry(settings.state_dir)
    if pid not in rows:
        raise NovaError(f"未知实例: {pid}")
    status = str(rows[pid].get("status", ""))
    if status != "graduated":
        raise NovaError(f"仅已毕业的实例可重新孵化，当前状态: {status}")
    led = Ledger(settings.ledger_path)
    try:
        last = led.rows("SELECT COALESCE(MAX(id), 0) AS m FROM tasks WHERE workspace_id=?", (pid,))
        marker = str(int(last[0]["m"]) if last else 0)
        led.set_meta(f"nova_streak_reset.{pid}", marker)
        led.set_meta(f"nova_stop.{pid}", "")
        led.set_meta(f"nova_heartbeat.{pid}", "")
        led.set_meta(f"nova_activity.{pid}", "")
        led.audit(username, "nova_reopened", f"workspace:{pid}", {"reason": "reopen for incubation"}, workspace_id=pid)
    finally:
        led.close()
    return update_status(settings, pid, "incubating", username, reason="reopen for incubation")


def update_status(settings: Settings, pid: str, status: str, username: str, reason: str = "") -> dict[str, Any]:
    rows = ws_mod.load_registry(settings.state_dir)
    if pid not in rows:
        raise NovaError(f"未知实例: {pid}")
    raw = dict(rows[pid])
    raw["status"] = status
    path = ws_mod.registry_path(settings.state_dir)
    rows[pid] = raw
    path.write_text(json.dumps({"workspaces": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ws_mod._CACHE[pid] = ws_mod._build({"id": pid, **raw})
    led = Ledger(settings.ledger_path)
    try:
        led.audit(username, f"nova_{status}", f"workspace:{pid}", {"reason": reason[:200]}, workspace_id=pid)
    finally:
        led.close()
    return {"ok": True, "profile_id": pid, "status": status}


def run_acceptance(root: Path, pkg: str, timeout: int = 180) -> tuple[bool, str]:
    """Instance acceptance suite: unittest discover in the instance repo (PYTHONPATH src)."""
    env = {**os.environ, "PYTHONPATH": str(root / "src")}
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(root / "tests"), "-t", str(root / "tests")],
        cwd=str(root),
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
    )
    tail = (proc.stdout or "")[-500:] + (proc.stderr or "")[-500:]
    return proc.returncode == 0, tail


def graduate(settings: Settings, pid: str, username: str) -> dict[str, Any]:
    """Human-verified release of an instance: acceptance green + no open work + tag."""
    rows = ws_mod.load_registry(settings.state_dir)
    if pid not in rows:
        raise NovaError(f"未知实例: {pid}")
    raw = rows[pid]
    if str(raw.get("status", "incubating")) != "incubating":
        raise NovaError(f"仅孵化中的实例可毕业，当前状态: {raw.get('status')}")
    root = Path(str(raw.get("root", "")))
    if not root.is_dir():
        raise NovaError(f"实例目录缺失: {root}")
    led = Ledger(settings.ledger_path)
    try:
        open_tasks = led.rows(
            "SELECT COUNT(*) AS n FROM tasks WHERE workspace_id=? AND status IN ('queued','leased','done')", (pid,)
        )
        if open_tasks and int(open_tasks[0]["n"]) > 0:
            raise NovaError("存在未完成的孵化任务，先处理队列再毕业")
        passed, tail = run_acceptance(root, str(raw.get("pkg", "")))
        if not passed:
            led.audit(username, "nova_graduate_failed", f"workspace:{pid}", {"detail": tail[-300:]}, workspace_id=pid)
            raise NovaError("验收命令未通过，无法毕业")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
        tag = f"graduated-{stamp}"
        _git(root, "tag", "-a", tag, "-m", f"graduated by {username}"[:200])
        req_rows = led.rows(
            "SELECT status, COUNT(*) AS n FROM requirements WHERE workspace_id=? GROUP BY status", (pid,)
        )
        calls = _today_llm_calls(led, pid)
        memo = [
            f"# 毕业报告 · {raw.get('project_name', pid)}",
            "",
            f"- 实例: `{pid}`",
            f"- 版本 tag: `{tag}`",
            f"- 验收人: {username} @ {utcnow()}",
            "- 需求: " + (", ".join(f"{r['status']}:{r['n']}" for r in req_rows) or "无"),
            f"- 今日累计 LLM 调用: {calls}",
            "",
            "## 验收输出（尾部）",
            "",
            "```",
            tail.strip()[-800:] or "(clean)",
            "```",
            "",
            "## 交接说明",
            "",
            "本目录已脱离 Molt 控制面独立维护：后续用你自己的 `git` / `python -m unittest`",
            "开发；Molt 侧保留审计链（nova_graduated 事件），实例转为 graduated 状态不再孵化。",
            "",
        ]
        (root / "GRADUATION.md").write_text("\n".join(memo), encoding="utf-8")
        _git(root, "add", "GRADUATION.md")
        _git(root, "commit", "-q", "-m", f"nova: graduation report {tag}")
        result = update_status(settings, pid, "graduated", username, reason=f"tag {tag}")
        result["tag"] = tag
        result["requirements"] = {str(r["status"]): int(r["n"]) for r in req_rows}
        result["acceptance_tail"] = tail[-300:]
        return result
    finally:
        led.close()


def incubate_once(settings: Settings, led: Ledger, log: Callable[[str], None], cycles: int = 1) -> dict[str, Any]:
    """One supervised incubation pass inside a nova-profile process.

    scout cycle (draft cards) -> steward ticks (split/task/create/review) interleaved
    with artisan runs until quiet or budget guard trips. No anchor, no deploy meta.
    """
    from . import artisan as artisan_mod
    from . import scout as scout_mod
    from . import steward as steward_mod
    from .llm import LLMClient, ledger_trace_sink

    repo = settings.repo_root
    pid = ws_mod.current_id()
    summary: dict[str, Any] = {"profile": pid, "scout": None, "tasks": 0, "reviews": 0}
    if not runtime_settings.get_bool(led, "nova.enabled", False):
        log("[nova] nova.enabled=false, skip incubation pass")
        summary["disabled"] = True
        return summary
    tripped = guard_breakers(settings, led, pid)
    if tripped:
        log(f"[nova] breaker tripped before pass: {tripped}")
        update_status(settings, pid, "paused", "system", reason=tripped)
        summary["paused"] = tripped
        return summary
    client_scout = LLMClient(settings, role="scout", trace=ledger_trace_sink(settings.ledger_path))
    client_steward = LLMClient(settings, role="steward", trace=ledger_trace_sink(settings.ledger_path))
    client_artisan = LLMClient(settings, role="artisan", trace=ledger_trace_sink(settings.ledger_path))
    # Role switches gate the supervisor too (1.6.1): a paused role must not be
    # worked around by incubation passes running its logic in-process.
    if runtime_settings.get_bool(led, "scout.enabled", True):
        try:
            summary["scout"] = scout_mod.run_cycle(settings, ledger=led, client=client_scout, log=log)
        except Exception as exc:
            log(f"[nova] scout cycle error: {type(exc).__name__}: {exc}")
    else:
        summary["scout"] = "skipped_by_switch"
        log("[nova] scout cycle skipped by switch scout.enabled")
    for _ in range(max(1, cycles) * 3):
        if not runtime_settings.get_bool(led, "steward.enabled", True):
            summary["steward"] = "skipped_by_switch"
            log("[nova] steward pass skipped by switch steward.enabled")
            break
        try:
            result = steward_mod.tick(settings, repo, led, client_steward, log)
        except Exception as exc:
            log(f"[nova] steward tick error: {type(exc).__name__}: {exc}")
            break
        if result.get("action") != "idle":
            summary["reviews"] += 1
        if not runtime_settings.get_bool(led, "artisan.enabled", True):
            summary["artisan"] = "skipped_by_switch"
            log("[nova] artisan run skipped by switch artisan.enabled")
            break
        worked = False
        for _ in range(2):
            try:
                done = artisan_mod.run_once(settings, repo, led, client_artisan, log, worker_name=f"nova-artisan-{os.getpid()}")
            except Exception as exc:
                log(f"[nova] artisan error: {type(exc).__name__}: {exc}")
                break
            if done is None:
                break
            worked = True
            summary["tasks"] += 1
        try:
            result = steward_mod.tick(settings, repo, led, client_steward, log)
            if result.get("action") != "idle":
                summary["reviews"] += 1
        except Exception as exc:
            log(f"[nova] steward tick error: {type(exc).__name__}: {exc}")
        if not worked:
            break
        tripped = guard_breakers(settings, led, pid)
        if tripped:
            log(f"[nova] breaker tripped mid-pass: {tripped}")
            update_status(settings, pid, "paused", "system", reason=tripped)
            summary["paused"] = tripped
            break
    return summary


def supervise(settings: Settings, pid: str, interval: float, log: Callable[[str], None]) -> None:
    """Long-running supervisor loop for one instance (started by `molt nova supervise`)."""
    current = ws_mod.current_id()
    if sandbox.PROFILE.id != pid or current != pid:
        raise NovaError(
            f"workspace profile mismatch: pid={pid} frozen={sandbox.PROFILE.id} current={current}; "
            "MOLT_WORKSPACE must be set before importing role modules"
        )
    led = Ledger(settings.ledger_path)
    pid_key = f"nova_supervisor.{pid}"
    led.set_meta(pid_key, str(os.getpid()))
    sandbox.write_heartbeat(led, "nova")
    # Keep the workspace heartbeat fresh during long LLM passes and the 900s sleep between them,
    # but stop writing the moment a pause/stop flag is set so the workshop row flips immediately.
    import threading

    stop_evt = threading.Event()

    def _heartbeat_loop() -> None:
        hb_led = Ledger(settings.ledger_path)
        try:
            while not stop_evt.is_set():
                if str(hb_led.get_meta(f"nova_stop.{pid}", "")) == "1":
                    break
                rows_hb = ws_mod.load_registry(settings.state_dir)
                if str(rows_hb.get(pid, {}).get("status", "incubating")) != "incubating":
                    break
                sandbox.write_heartbeat(hb_led, "nova", pid=os.getpid())
                stop_evt.wait(5.0)
        finally:
            hb_led.close()

    threading.Thread(target=_heartbeat_loop, daemon=True, name=f"hb-nova-{pid}").start()
    log(f"[nova] supervising {pid} root={settings.repo_root} interval={int(interval)}s")
    try:
        while True:
            if str(led.get_meta(f"nova_stop.{ws_mod.current_id()}", "")) == "1":
                log("[nova] stop flag set, exiting supervisor")
                break
            if not runtime_settings.get_bool(led, "nova.enabled", False):
                log("[nova] nova.enabled=false, exiting supervisor")
                break
            rows_now = ws_mod.load_registry(settings.state_dir)
            status_now = str(rows_now.get(ws_mod.current_id(), {}).get("status", "incubating"))
            if status_now != "incubating":
                log(f"[nova] instance status is {status_now}, exiting supervisor")
                break
            # NOTE: `molt_halted` is the host loop's pause flag (operator pause or the
            # host/incubation mutex) — incubation is supposed to run exactly while the host
            # is halted, so it must not pause this loop. The mutex is enforced at start
            # (workshop.start pauses siblings); self starting flips our status/stop flag.
            try:
                summary = incubate_once(settings, led, log)
                log(f"[nova] pass done: tasks={summary['tasks']} reviews={summary['reviews']}")
            except Exception as exc:
                log(f"[nova] pass failed: {type(exc).__name__}: {exc}")
            sandbox.write_heartbeat(led, "nova")
            import time

            for _ in range(int(interval) // 5):
                if str(led.get_meta(f"nova_stop.{ws_mod.current_id()}", "")) == "1":
                    break
                rows_sleep = ws_mod.load_registry(settings.state_dir)
                if str(rows_sleep.get(ws_mod.current_id(), {}).get("status", "incubating")) != "incubating":
                    break
                time.sleep(5)
    finally:
        stop_evt.set()
        try:
            if str(led.get_meta(pid_key, "")) == str(os.getpid()):
                led.set_meta(pid_key, "")
            beat = sandbox.read_heartbeat(led, "nova", workspace_id=pid)
            if beat is None or beat[0] == os.getpid():
                led.set_meta(sandbox.heartbeat_key("nova", workspace_id=pid), "")
        except Exception:
            pass
        led.close()
