"""Workshop lifecycle: one list, one mutex, one place to start/pause.

The workshop is the single entry point for every evolution instance: the host
(``self``) and the incubated projects (``nova-*``).  It enforces the mutex that
the console promises:

* self running  =>  every incubating instance is paused;
* an incubating instance running  =>  self is paused;
* incubating instances may run in parallel, up to ``workshop.max_incubating``.

All lifecycle actions are audited on the shared ledger.
"""
from __future__ import annotations

from typing import Any

from . import console_actions, nova as nova_mod, runtime_settings, sandbox, workspace as ws_mod
from .budget import day_cap
from .ledger import Ledger

MAX_INCUBATING_KEY = "workshop.max_incubating"
DEFAULT_MAX_INCUBATING = 2
SELF_ID = ws_mod.DEFAULT_WORKSPACE_ID


class WorkshopError(ValueError):
    """Invalid lifecycle request (bad workspace, wrong state, limit reached)."""


def _halted(led: Ledger) -> bool:
    return str(led.get_meta(console_actions.HALT_KEY, "")) == "1"


ALIVE_SECONDS = 120


def self_alive(led: Ledger, settings: Any, max_age: float = ALIVE_SECONDS) -> bool:
    """Host is alive when not halted AND at least one role heartbeat is fresh."""
    if str(led.get_meta(console_actions.HALT_KEY, "")) == "1":
        return False
    for role in ("scout", "steward", "artisan"):
        beat = sandbox.read_heartbeat(led, role, workspace_id=SELF_ID)
        if beat and (utcnow_ts() - beat[1]) <= max_age:
            return True
    return False


def self_running(led: Ledger) -> bool:
    return not _halted(led)


def max_incubating(led: Ledger) -> int:
    return max(0, runtime_settings.get_int(led, MAX_INCUBATING_KEY, DEFAULT_MAX_INCUBATING))


def incubating_registered(settings: Any) -> list[str]:
    rows = ws_mod.load_registry(settings.state_dir)
    return [pid for pid, raw in rows.items() if str((raw or {}).get("status", "")) == "incubating"]


def list_workspaces(settings: Any) -> dict[str, Any]:
    """One row per workspace: the host first, then the incubating projects."""
    led = Ledger(settings.ledger_path)
    try:
        items: list[dict[str, Any]] = []
        items.append(
            {
                "profile_id": SELF_ID,
                "name": "Molt",
                "mode": "self",
                "status": "active" if self_running(led) else "paused",
                "root": str(settings.repo_root),
                "pkg": "molt",
                "goal": "",
                "created_at": "",
                "created_by": "",
                "head": _head(settings.repo_root),
                "heartbeats": {
                    role: _beat_age(led, role, SELF_ID) for role in ("scout", "steward", "artisan")
                },
                "last_event": _last_event_ts(led, SELF_ID),
                "today_llm": nova_mod._today_llm_calls(led, SELF_ID),
                "llm_quota": day_cap(settings, led),
                "requirements": {
                    str(r["status"]): int(r["n"])
                    for r in led.rows(
                        "SELECT status, COUNT(*) AS n FROM requirements WHERE workspace_id=? GROUP BY status",
                        (SELF_ID,),
                    )
                },
                "open_tasks": 0,
                "breaker": "",
                "alive": self_alive(led, settings),
            }
        )
        rows = nova_mod.instances(settings)
        # Archived (deleted) workspaces stay on disk for auditability but leave the workshop list.
        rows = [row for row in rows if str(row.get("status", "")) != "archived"]
        for row in rows:
            beats = row.get("heartbeats") or {}
            sup = beats.get("nova")
            status = str(row.get("status", ""))
            # Only an incubating instance with a fresh supervisor heartbeat counts as alive;
            # a paused instance must not keep looking alive just because its last beat is <120s old.
            row["alive"] = bool(status == "incubating" and sup is not None and sup <= ALIVE_SECONDS)
        items.extend(rows)
        return {
            "items": items,
            "nova_enabled": runtime_settings.get_bool(led, "nova.enabled", False),
            "mutex": {
                "self_running": self_running(led),
                "self_alive": self_alive(led, settings),
                "incubating_registered": incubating_registered(settings),
                "alive_incubating": alive_incubating(settings),
                "max_incubating": max_incubating(led),
            },
        }
    finally:
        led.close()


def _last_event_ts(led: Ledger, wid: str) -> str:
    rows = led.rows("SELECT MAX(ts) AS ts FROM events WHERE workspace_id = ?", (wid,))
    return str(rows[0]["ts"] or "") if rows else ""


def _head(root: Any) -> str:
    try:
        import subprocess

        out = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return out.stdout.strip() if out.returncode == 0 else ""
    except Exception:
        return ""


def _beat_age(led: Ledger, role: str, wid: str) -> int | None:
    beat = sandbox.read_heartbeat(led, role, workspace_id=wid)
    if not beat:
        return None
    return max(0, int(utcnow_ts() - beat[1]))


def utcnow_ts() -> float:
    import time

    return time.time()


def _check_id(settings: Any, ws_id: str) -> dict[str, Any]:
    rows = ws_mod.load_registry(settings.state_dir)
    raw = rows.get(ws_id)
    if raw is None:
        raise WorkshopError(f"unknown workspace: {ws_id}")
    return raw


def start(settings: Any, ws_id: str, *, username: str) -> dict[str, Any]:
    """Start a workspace, honouring the mutex and the parallel limit."""
    led = Ledger(settings.ledger_path)
    try:
        if ws_id == SELF_ID:
            paused: list[str] = []
            for pid in incubating_registered(settings):
                nova_mod.update_status(settings, pid, "paused", username, reason=f"mutex: start self by {username}")
                led.set_meta(f"nova_stop.{pid}", "1")
                paused.append(pid)
            console_actions.control_loop(settings, "start", username=username)
            led.audit(username, "workshop.start", "workspace:self", {"paused": paused}, workspace_id=SELF_ID)
            return {"ok": True, "workspace": SELF_ID, "status": "active", "paused": paused, "stopped_self": False}

        if not runtime_settings.get_bool(led, "nova.enabled", False):
            raise WorkshopError("孵化模式未开启：请在「系统设置 → 功能开关」开启「孵化模式（Nova）」后再启动孵化")
        raw = _check_id(settings, ws_id)
        status = str(raw.get("status", "incubating"))
        if status == "archived":
            raise WorkshopError(f"workspace {ws_id} is {status} and cannot be started")
        if status == "graduated":
            nova_mod.reopen(settings, ws_id, username)
            status = "incubating"
        if status == "incubating":
            # Already registered as incubating (e.g. supervisor died): re-arming must still
            # honour the host/incubation mutex so the supervisor can pass guard_start.
            stopped_self = False
            if self_running(led):
                console_actions.control_loop(settings, "stop", username=username)
                led.set_meta(console_actions.HALT_REASON_KEY, f"mutex: start {ws_id}")
                stopped_self = True
            led.audit(username, "workshop.start", f"workspace:{ws_id}", {"stopped_self": stopped_self, "rearm": True}, workspace_id=ws_id)
            return {"ok": True, "workspace": ws_id, "status": "incubating", "paused": [], "stopped_self": stopped_self}
        running = incubating_registered(settings)
        limit = max_incubating(led)
        if len(running) >= limit:
            raise WorkshopError(
                f"parallel limit reached ({limit}); running: {', '.join(running) or '(none)'}"
            )
        stopped_self = False
        if self_running(led):
            console_actions.control_loop(settings, "stop", username=username)
            led.set_meta(console_actions.HALT_REASON_KEY, f"mutex: start {ws_id}")
            stopped_self = True
        nova_mod.resume(settings, ws_id, username)
        led.audit(username, "workshop.start", f"workspace:{ws_id}", {"stopped_self": stopped_self}, workspace_id=ws_id)
        return {"ok": True, "workspace": ws_id, "status": "incubating", "paused": [], "stopped_self": stopped_self}
    finally:
        led.close()


def pause(settings: Any, ws_id: str, *, username: str) -> dict[str, Any]:
    led = Ledger(settings.ledger_path)
    try:
        if ws_id == SELF_ID:
            console_actions.control_loop(settings, "stop", username=username)
            led.audit(username, "workshop.pause", "workspace:self", {}, workspace_id=SELF_ID)
            return {"ok": True, "workspace": SELF_ID, "status": "paused"}
        raw = _check_id(settings, ws_id)
        if str(raw.get("status", "incubating")) != "incubating":
            return {"ok": True, "workspace": ws_id, "status": str(raw.get("status", ""))}
        nova_mod.update_status(settings, ws_id, "paused", username, reason="workshop pause")
        led.set_meta(f"nova_stop.{ws_id}", "1")
        # Immediate UI feedback: clear the instance heartbeat/activity so the workshop row
        # flips to paused right away instead of waiting 120s for heartbeat expiry.
        led.set_meta(sandbox.heartbeat_key("nova", workspace_id=ws_id), "")
        led.set_meta(sandbox.activity_key("nova", workspace_id=ws_id), "")
        led.audit(username, "workshop.pause", f"workspace:{ws_id}", {}, workspace_id=ws_id)
        return {"ok": True, "workspace": ws_id, "status": "paused"}
    finally:
        led.close()


EDITABLE_FIELDS = ("project_name", "goal", "llm_quota")


def update(settings: Any, ws_id: str, *, username: str, fields: dict[str, Any]) -> dict[str, Any]:
    """Edit friendly fields.  ``root`` is immutable (changing it would swap projects)."""
    if ws_id == SELF_ID:
        raise WorkshopError("the host workspace is configured through SEED.md, not the workshop")
    if "root" in fields:
        raise WorkshopError("root is immutable")
    raw = _check_id(settings, ws_id)
    new = dict(raw)
    for key in EDITABLE_FIELDS:
        if key not in fields or fields[key] is None:
            continue
        if key == "llm_quota":
            try:
                value = int(fields[key])
            except (TypeError, ValueError):
                raise WorkshopError("llm_quota must be an integer") from None
            if value < 0 or value > 10000:
                raise WorkshopError("llm_quota out of range (0..10000)")
            new["llm_quota"] = value
        else:
            text = str(fields[key]).strip()
            if not text and key == "project_name":
                raise WorkshopError("project_name is required")
            new[key] = text[:400]
    ws_mod.register_profile(settings.state_dir, ws_id, new)
    led = Ledger(settings.ledger_path)
    try:
        led.audit(username, "workshop.update", f"workspace:{ws_id}", {k: new.get(k) for k in EDITABLE_FIELDS}, workspace_id=ws_id)
    finally:
        led.close()
    return {"ok": True, "workspace": ws_id, "llm_quota": new.get("llm_quota", 0)}


def delete(settings: Any, ws_id: str, *, username: str) -> dict[str, Any]:
    """Soft delete: archive the registry entry and stop its supervisor; keep the directory."""
    if ws_id == SELF_ID:
        raise WorkshopError("the host workspace cannot be deleted")
    raw = _check_id(settings, ws_id)
    status = str(raw.get("status", "incubating"))
    if status == "archived":
        return {"ok": True, "workspace": ws_id, "status": "archived"}
    ws_mod.register_profile(settings.state_dir, ws_id, {**raw, "status": "archived"})
    led = Ledger(settings.ledger_path)
    try:
        led.set_meta(f"nova_stop.{ws_id}", "1")
        led.audit(username, "workshop.delete", f"workspace:{ws_id}", {"previous_status": status}, workspace_id=ws_id)
    finally:
        led.close()
    return {"ok": True, "workspace": ws_id, "status": "archived"}


def scoped_settings(settings: Any, ws_id: str) -> Any:
    """A Settings view whose repo_root (and sources) point at one workspace."""
    if ws_id == SELF_ID:
        from . import world as world_mod

        return world_mod.apply_source_overrides(settings, SELF_ID)
    from dataclasses import replace
    from pathlib import Path

    raw = _check_id(settings, ws_id)
    root = Path(str(raw.get("root") or settings.repo_root))
    base = replace(
        settings,
        repo_root=root,
        requirements_dir=root / "requirements",
        github_watchlist=tuple(raw.get("github_watchlist") or settings.github_watchlist),
        arxiv_queries=tuple(raw.get("arxiv_queries") or settings.arxiv_queries),
    )
    from . import world as world_mod

    return world_mod.apply_source_overrides(base, ws_id)


def guard_start(settings: Any, wid: str) -> str | None:
    """Refuse a CLI start when a sibling workspace is alive (mirror of the console mutex).

    The console pauses siblings before starting; the CLI has no supervisor to do that,
    so it fails closed instead of running two loops against one ledger.
    """
    if wid != SELF_ID:
        _check_id(settings, wid)
    for item in list_workspaces(settings)["items"]:
        if item["profile_id"] == wid or not item.get("alive"):
            continue
        if wid == SELF_ID:
            return f"incubating instance '{item['profile_id']}' is running; pause it first"
        return "host workspace 'self' is running; pause it first"
    return None


def spawn_supervisor(settings: Any, wid: str, *, username: str = "") -> dict[str, Any]:
    """Launch the supervisor process for a workspace unless one is already alive.

    The console's Start button only flips the halt flag; without this the UI would
    read "not running (no heartbeat)" until someone ran `molt anchor` by hand.
    Returns ``{"spawned": bool, "pid": int|None, "reason": str}``.
    """
    import os
    import subprocess
    import sys
    from pathlib import Path

    items = list_workspaces(settings)["items"]
    item = next((i for i in items if i["profile_id"] == wid), None)
    if item is None:
        raise WorkshopError(f"unknown workspace: {wid}")
    if wid != SELF_ID:
        led = Ledger(settings.ledger_path)
        try:
            enabled = runtime_settings.get_bool(led, "nova.enabled", False)
        finally:
            led.close()
        if not enabled:
            return {"spawned": False, "pid": None, "reason": "孵化模式未开启（nova.enabled=false）"}
    if item.get("alive"):
        return {"spawned": False, "pid": None, "reason": "already running"}
    if wid != SELF_ID:
        led = Ledger(settings.ledger_path)
        try:
            prev_pid = str(led.get_meta(f"nova_supervisor.{wid}", "") or "")
        finally:
            led.close()
        if prev_pid.isdigit():
            try:
                from .anchor import _pid_alive

                if _pid_alive(int(prev_pid)):
                    return {"spawned": False, "pid": int(prev_pid), "reason": "already running"}
            except Exception:
                pass
    if str(os.environ.get("MOLT_WORKSHOP_SPAWN", "1")) == "0":
        return {"spawned": False, "pid": None, "reason": "spawn disabled (MOLT_WORKSHOP_SPAWN=0)"}
    root = Path(str(settings.repo_root))
    if not (root / ".git").exists():
        return {"spawned": False, "pid": None, "reason": "not a git repository"}
    log_dir = Path(settings.state_dir) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / ("anchor.log" if wid == SELF_ID else f"supervisor-{wid}.log")
    if wid == SELF_ID:
        cmd = [sys.executable, "-m", "molt", "anchor"]
    else:
        cmd = [sys.executable, "-m", "molt", "nova", "supervise", wid]
    env = dict(os.environ)
    src_dir = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = src_dir + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    with open(log_path, "ab") as fh:
        proc = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
            cmd,
            cwd=str(root),
            stdout=fh,
            stderr=fh,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
            env=env,
        )
    led = Ledger(settings.ledger_path)
    try:
        led.audit(
            username or "system",
            "workshop.spawn",
            f"workspace:{wid}",
            {"pid": int(proc.pid), "cmd": cmd[1:], "log": str(log_path)},
            workspace_id=wid,
        )
    finally:
        led.close()
    return {"spawned": True, "pid": int(proc.pid), "reason": "", "log": str(log_path)}


def _git_tags(root: Any) -> list[dict[str, str]]:
    import subprocess

    try:
        out = subprocess.run(
            ["git", "-C", str(root), "tag", "--list", "--sort=-creatordate", "--format=%(refname:short)|%(creatordate:iso8601)"],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except Exception:
        return []
    tags: list[dict[str, str]] = []
    for line in (out.stdout or "").splitlines():
        if "|" in line:
            name, when = line.split("|", 1)
            tags.append({"name": name.strip(), "created_at": when.strip()})
    return tags[:20]


def detail(settings: Any, ws_id: str) -> dict[str, Any]:
    """Per-workspace payloads for the five tabs that are not plain tables."""
    from . import api as api_mod

    if ws_id != SELF_ID:
        _check_id(settings, ws_id)
    sc = scoped_settings(settings, ws_id)
    led = Ledger(settings.ledger_path)
    try:
        beats = {
            role: _beat_age(led, role, ws_id) for role in ("scout", "steward", "artisan", "nova")
        }
        event_payload = api_mod.list_events(settings, workspace=ws_id, limit=20)
    finally:
        led.close()
    seed = api_mod.get_seed(sc, workspace=ws_id)
    sources = api_mod.get_sources(sc, workspace=ws_id)
    features = api_mod.get_features(sc, workspace=ws_id)
    versions = api_mod.list_versions(sc, workspace=ws_id)
    if ws_id != SELF_ID:
        versions["git_tags"] = _git_tags(sc.repo_root)
    sources = {**sources, "watchlist": list(sc.github_watchlist), "queries": list(sc.arxiv_queries)}
    return {
        "workspace": ws_id,
        "seed": seed,
        "sources": sources,
        "features": features,
        "versions": versions,
        "roles": {"beats": beats, "events": event_payload.get("items", [])},
    }


def alive_incubating(settings: Any) -> list[str]:
    """Incubating instances whose supervisor heartbeat is fresh."""
    led = Ledger(settings.ledger_path)
    try:
        out = []
        rows = ws_mod.load_registry(settings.state_dir)
        for pid in incubating_registered(settings):
            if str(rows.get(pid, {}).get("status", "")) != "incubating":
                continue
            beat = sandbox.read_heartbeat(led, "nova", workspace_id=pid)
            if beat and (utcnow_ts() - beat[1]) <= ALIVE_SECONDS:
                out.append(pid)
        return out
    finally:
        led.close()


def budget(settings: Any) -> dict[str, Any]:
    """Global daily LLM budget vs how many *live* incubating instances share it."""
    from . import budget as budget_mod

    led = Ledger(settings.ledger_path)
    try:
        cap = day_cap(settings, led)
        running = alive_incubating(settings)
    finally:
        led.close()
    try:
        used = int(getattr(budget_mod.daily_budget(settings.state_dir, cap), "calls", 0))
    except Exception:
        used = 0
    share = cap // max(1, len(running)) if running else cap
    return {
        "global_max": cap,
        "used": used,
        "remaining": max(0, cap - used),
        "alive_incubating": running,
        "per_instance_share": share,
    }
