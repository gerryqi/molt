"""Scout: every N seconds look at itself (Ledger snapshot), poll the world (GitHub/arXiv),
ask the LLM for self-iteration requirements, and write requirement markdown + Ledger rows.
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import features, internal_tasks, planner, runtime_settings, sandbox, seed, world
from . import workspace as _workspace
from .budget import daily_budget, role_cap, tokens_exhausted
from .config import Settings
from .ledger import Ledger, format_snapshot


def record_recovery_on_success(
    ledger: "world.RecoveryLedger",
    *,
    failed_signature: str,
    edit_summary: str,
    retried: bool,
    task_id: str = "",
) -> dict[str, Any] | None:
    """Write a recovery case only when Artisan succeeded after a feedback retry."""
    if not retried:
        return None
    return ledger.write(failed_signature, edit_summary, task_id=task_id)


def retry_submit_with_recovery(
    ledger: "world.RecoveryLedger",
    attempt: Callable[[], tuple[bool, str, str]],
    *,
    task_id: str = "",
) -> tuple[bool, str, str]:
    """Run an Artisan submit attempt; retry once with feedback and record recovery on success."""
    ok, feedback, edit_summary = attempt()
    if ok:
        return ok, feedback, edit_summary
    first_feedback = feedback
    ok2, feedback2, edit_summary2 = attempt()
    if not ok2:
        return ok2, feedback2, edit_summary2
    record_recovery_on_success(
        ledger,
        failed_signature=first_feedback,
        edit_summary=edit_summary2,
        retried=True,
        task_id=task_id,
    )
    return ok2, feedback2, edit_summary2


def _run_case_script(src_dir: Any, script: str) -> tuple[bool, bool, str]:
    """Run a case script inside src_dir via runpy; return (ran, ok, detail)."""
    import runpy

    root = Path(str(src_dir))
    if not root.is_dir():
        return False, False, "dir_missing"
    target = root / script
    if not target.is_file():
        return False, False, f"script_missing:{script}"
    try:
        runpy.run_path(str(target), run_name="__main__")
        return True, True, "ok"
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
        return True, code == 0, f"exit={code}"
    except Exception as exc:
        return True, False, f"{type(exc).__name__}: {exc}"


def _record_counterfactual_event(ledger: Any, result: dict[str, Any]) -> None:
    event = {
        "kind": "counterfactual_attribution",
        "candidate_tag": result.get("candidate_tag", ""),
        "prev_tag": result.get("prev_tag", ""),
        "cause": result.get("cause", ""),
        "cmd": result.get("cmd", ""),
    }
    if ledger is None:
        return
    audit_fn = getattr(ledger, "audit", None)
    if callable(audit_fn):
        try:
            audit_fn("scout", "counterfactual_attribution", "scout:counterfactual", event)
            return
        except Exception:
            pass
    events = getattr(ledger, "events", None)
    if isinstance(events, list):
        events.append(event)


def attribute_failure(
    prev_src: str,
    cand_src: str,
    cmd: str,
    *,
    ledger: Any = None,
    candidate_tag: str = "",
    prev_tag: str = "",
) -> dict[str, Any]:
    """Counterfactual replay to attribute a rerun failure.

    Runs `cmd` in `prev_src` and `cand_src`: both fail -> "preexisting";
    only cand fails -> "regression"; cannot run prev/cand -> "unknown" (ok=True always).
    Writes an event carrying candidate_tag, prev_tag and cause to the ledger.
    """
    parts = str(cmd or "").split()
    script = parts[-1] if parts else str(cmd or "")
    prev_ran, prev_ok, prev_detail = _run_case_script(prev_src, script)
    cand_ran, cand_ok, cand_detail = _run_case_script(cand_src, script)
    if not prev_ran or not cand_ran:
        cause = "unknown"
    elif not prev_ok:
        cause = "preexisting"
    elif not cand_ok:
        cause = "regression"
    else:
        cause = "passed"
    result = {
        "ok": True,
        "cause": cause,
        "cmd": str(cmd or ""),
        "candidate_tag": str(candidate_tag or ""),
        "prev_tag": str(prev_tag or ""),
        "prev": {"ran": prev_ran, "ok": prev_ok, "detail": prev_detail},
        "cand": {"ran": cand_ran, "ok": cand_ok, "detail": cand_detail},
    }
    _record_counterfactual_event(ledger, result)
    return result


# Idle backoff: when the world keeps returning nothing new, slow the poll down instead of
# burning a cycle every interval. The streak resets as soon as one fresh item shows up.
IDLE_STREAK_KEY = "scout_idle_streak"
IDLE_BACKOFF_START = 3
MAX_IDLE_INTERVAL = 1800

# Idle halt: when the world has produced nothing fresh for a long time AND there is no pending
# work in the Ledger, Scout asks Anchor to stop every role. Anchor then only runs a slow
# probe cycle every HALF_AN_HOUR until the world (or the Ledger) produces something new.
LAST_FRESH_KEY = "scout_last_fresh_ts"
HALT_KEY = "molt_halted"
HALT_REASON_KEY = "molt_halt_reason"
HALT_SINCE_KEY = "molt_halt_since"
IDLE_HALT_SECONDS = int(os.environ.get("MOLT_IDLE_HALT_SECONDS", "0"))

INTROSPECT_COOLDOWN_SECONDS = 3600

STALE_KNOWLEDGE_CYCLE_THRESHOLD = 3
CURRENT_CYCLE_KEY = "current_cycle"


def filter_stale_knowledge(
    ledger: Any,
    entries: list[dict[str, Any]],
    current_cycle: int,
) -> list[dict[str, Any]]:
    """Return entries excluding stale ones; write stale_skipped events for skipped."""
    kept: list[dict[str, Any]] = []
    for entry in entries:
        last = entry.get("last_validated_cycle")
        if last is not None:
            try:
                diff = int(current_cycle) - int(last)
            except (TypeError, ValueError):
                diff = 0
            if diff > STALE_KNOWLEDGE_CYCLE_THRESHOLD:
                eid = str(entry.get("id", entry.get("external_id", "unknown")))
                try:
                    ledger.audit(
                        "scout",
                        "stale_skipped",
                        f"knowledge:{eid}",
                        {"entry_id": eid, "cycle_diff": diff},
                    )
                except Exception:
                    pass
                continue
        kept.append(entry)
    return kept


def _introspect_key() -> str:
    from . import workspace as _ws

    wid = _ws.current_id()
    return "introspect_last_ts" if wid == "self" else f"introspect_last_ts.{wid}"


INTROSPECT_LAST_TS_KEY = "introspect_last_ts"


def idle_interval(interval: int, streak: int, max_interval: int = MAX_IDLE_INTERVAL) -> float:
    """Effective poll interval after `streak` consecutive empty cycles (never below the base interval)."""
    if streak < IDLE_BACKOFF_START:
        return float(interval)
    backed = min(max_interval, interval * (2 ** (streak - IDLE_BACKOFF_START + 1)))
    return float(max(interval, backed))


def ws_meta_key(base: str) -> str:
    """Scope an idle-tracking meta key by workspace (self keeps the bare name)."""
    wid = _workspace.current_id()
    return base if wid in ("", "self") else f"{base}.{wid}"


def update_idle_streak(ledger: Ledger, fresh: int) -> int:
    """Bump the empty-cycle streak in Ledger meta (reset to 0 when fresh items arrived)."""
    key = ws_meta_key(IDLE_STREAK_KEY)
    try:
        prev = int(ledger.get_meta(key, "0") or 0)
    except ValueError:
        prev = 0
    streak = 0 if fresh else prev + 1
    try:
        ledger.set_meta(key, str(streak))
    except Exception:
        pass
    return streak


def update_last_fresh(ledger: Ledger, fresh: int, now: float | None = None) -> float:
    """Return (and persist) the timestamp of the last cycle that produced fresh world items."""
    now = time.time() if now is None else now
    key = ws_meta_key(LAST_FRESH_KEY)
    raw = ledger.get_meta(key, "")
    if fresh:
        ledger.set_meta(key, f"{now:.3f}")
        return now
    try:
        return float(raw)
    except (TypeError, ValueError):
        ledger.set_meta(key, f"{now:.3f}")
        return now


def pending_work_count(ledger: Ledger) -> int:
    """Open work in the Ledger for the current workspace (proposed/building + queued/leased/done)."""
    wid = _workspace.current_id()
    rows = ledger.rows(
        "SELECT (SELECT COUNT(*) FROM requirements WHERE status IN ('proposed', 'building')"
        " AND workspace_id = ?)"
        " + (SELECT COUNT(*) FROM tasks WHERE status IN ('queued', 'leased', 'done')"
        " AND workspace_id = ?) AS n",
        (wid, wid),
    )
    try:
        return int(rows[0]["n"] or 0)
    except Exception:
        return 0


# Idle-halt must never fire inside a deploy window: the anchor restarts roles on a pending
# snapshot and judges it healthy by fresh heartbeats for ~45s, but a halt request makes this
# process return right after its first cycle, so the deploy would always fail (seen with
# v-REQ-20261229-0531-1-t103: budget-drained world + empty ledger => halt on first cycle).
HALT_GRACE_SECONDS = 90.0


def halt_suppression(ledger: Ledger, proc_started: float, now: float | None = None) -> str:
    """Why a halt request must be skipped now ('' when the halt may proceed)."""
    if str(ledger.get_meta("pending_version", "") or "").strip():
        return "deploy_in_flight"
    if (time.time() if now is None else now) - proc_started < HALT_GRACE_SECONDS:
        return "process_start_grace"
    return ""


def halt_decision(idle_seconds: float, pending: int, halt_seconds: int | None = None) -> dict[str, Any]:
    """Decide whether the idle halt condition is met."""
    limit = IDLE_HALT_SECONDS if halt_seconds is None else int(halt_seconds)
    if pending > 0:
        return {"halt": False, "reason": f"pending_work={pending}", "idle_seconds": idle_seconds, "limit": limit}
    if idle_seconds >= limit:
        return {
            "halt": True,
            "reason": f"世界 {int(idle_seconds)} 秒无新条目（阈值 {limit}s）且账本无待办",
            "idle_seconds": idle_seconds,
            "limit": limit,
        }
    return {
        "halt": False,
        "reason": f"idle {int(idle_seconds)}s < {limit}s",
        "idle_seconds": idle_seconds,
        "limit": limit,
    }


def request_halt(ledger: Ledger, reason: str) -> None:
    """Ask Anchor to stop every role (empty-cycle stop condition reached)."""
    ledger.set_meta(HALT_KEY, "1")
    ledger.set_meta(HALT_REASON_KEY, reason)
    ledger.set_meta(HALT_SINCE_KEY, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    try:
        ledger.audit("scout", "idle_halt", "molt:loop", {"reason": reason[:300]})
    except Exception:
        pass
    sandbox.set_activity(ledger, "scout", "空转停止：已请求锚停掉全体角色", detail=reason[:200], phase="halted")


def _req_id_from_filename(name: str) -> str:
    stem = Path(name).stem
    parts = stem.split("-")
    if len(parts) >= 4 and parts[0].startswith("REQ"):
        return "-".join(parts[:4])
    return stem


RECHECK_COUNTS_KEY = "scout_recheck_counts"
RECHECK_MAX = 2


def apply_mark_seen_policy(
    ledger: "Ledger",
    fresh: list[dict[str, Any]],
    drafts_count: int,
    rejected_count: int,
) -> None:
    """Decide whether to mark fresh items as seen.

    - drafts_count >= 1 or rejected_count == 0: mark seen immediately.
    - drafts_count == 0 and rejected_count > 0: increment recheck; force mark at RECHECK_MAX.
    """
    if drafts_count >= 1 or rejected_count == 0:
        ledger.mark_seen([item["external_id"] for item in fresh])
        return
    try:
        counts = json.loads(ledger.get_meta(RECHECK_COUNTS_KEY, "{}") or "{}")
    except Exception:
        counts = {}
    force_seen: list[str] = []
    for item in fresh:
        eid = item["external_id"]
        counts[eid] = int(counts.get(eid, 0)) + 1
        if counts[eid] >= RECHECK_MAX:
            force_seen.append(eid)
    if force_seen:
        ledger.mark_seen(force_seen)
    try:
        ledger.set_meta(RECHECK_COUNTS_KEY, json.dumps(counts))
    except Exception:
        pass


def is_title_in_deployed(title: str, deployed_titles: set[str] | list[str] | frozenset[str]) -> bool:
    """Return True when title matches any entry in the deployed titles collection."""
    normalized = " ".join(str(title or "").lower().split())
    if not normalized:
        return False
    deployed_normalized = {" ".join(str(t or "").lower().split()) for t in deployed_titles}
    return normalized in deployed_normalized


def scan_batch(
    items: list[dict[str, Any]],
    deployed_titles: set[str] | list[str] | frozenset[str] | None = None,
) -> dict[str, Any]:
    """Filter items whose title matches deployed titles; return kept items and skipped_count."""
    deployed = deployed_titles or set()
    kept: list[dict[str, Any]] = []
    skipped_count = 0
    for item in items:
        title = item.get("title", "") if isinstance(item, dict) else ""
        if is_title_in_deployed(title, deployed):
            skipped_count += 1
        else:
            kept.append(item)
    return {"items": kept, "skipped_count": skipped_count}


def run_cycle(
    settings: Settings,
    *,
    ledger: Ledger | None = None,
    client: Any | None = None,
    collect: Callable[[Settings, Callable[[str], None]], list[dict[str, Any]]] | None = None,
    log: Callable[[str], None] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """One Scout cycle: snapshot self -> fetch world -> filter unseen -> LLM -> markdown + Ledger."""
    log = log or (lambda _m: None)
    started = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
    collect = collect or world.collect_world
    own_ledger = ledger is None
    if ledger is None:
        ledger = Ledger(settings.ledger_path)
    if client is None:
        from .llm import LLMClient, ledger_trace_sink

        client = LLMClient(settings, role="scout", trace=ledger_trace_sink(settings.ledger_path))

    summary: dict[str, Any] = {
        "started_at": started,
        "snapshot": ledger.self_snapshot(),
        "fetched": 0,
        "fresh": 0,
        "written": [],
        "requirements": [],
        "errors": [],
    }
    llm_called = False
    llm_budget = None
    try:
        snapshot_text = format_snapshot(summary["snapshot"])
        log(f"[scout] {started} self snapshot: {snapshot_text.splitlines()[0]}")
        seed_info = seed.load_seed(settings.repo_root)
        seed_info = seed.scope_info(seed_info, _workspace.current_id())
        seed_ver = seed.ensure_seed_version(ledger, seed_info)
        tree_nodes = features.sync(ledger, settings.repo_root)
        tree_text = features.tree_text(tree_nodes)
        valid_node_ids = {node["id"] for node in tree_nodes}
        summary["seed_version"] = seed_ver
        log(f"[scout] seed v{seed_ver} mode={seed_info.get('mode')} features={len(tree_nodes)}")
        sandbox.set_activity(
            ledger,
            "scout",
            "巡查世界：抓取 GitHub / arXiv 新条目",
            detail=f"seed v{seed_ver} · 功能树 {len(tree_nodes)} 节点",
            phase="fetching",
        )
        try:
            _cycle_raw = str(ledger.get_meta(CURRENT_CYCLE_KEY, "0") or "0")
            _current_cycle = int(_cycle_raw)
            _fetch_fn = getattr(ledger, "recent_prompt_knowledge", None) or getattr(
                ledger, "recent_knowledge", None
            )
            if callable(_fetch_fn):
                _all_knowledge = list(_fetch_fn(50))
                filter_stale_knowledge(ledger, _all_knowledge, _current_cycle)
        except Exception:
            pass
        enabled = {
            "arxiv": runtime_settings.get_bool(ledger, "sources.arxiv.enabled", True),
            "github": runtime_settings.get_bool(ledger, "sources.github.enabled", True),
        }
        if collect is world.collect_world:
            fetch_settings = world.apply_source_overrides(settings)
            items = world.collect_world(
                fetch_settings,
                log,
                enabled=enabled,
                refresh_seconds=runtime_settings.get_int(
                    ledger, "world.refresh_seconds", world.WORLD_DEFAULT_REFRESH_SECONDS
                ),
                seen_check=lambda eid: ledger.is_seen(eid),
            )
        else:
            items = collect(settings, log)
        summary["fetched"] = len(items)
        fresh = [
            item
            for item in items
            if not ledger.is_seen(item["external_id"]) and not internal_tasks.is_internal_item(item)
        ]
        summary["fresh"] = len(fresh)
        log(f"[scout] fetched={len(items)} fresh={len(fresh)}")
        sandbox.set_activity(
            ledger,
            "scout",
            "筛选本轮新条目" if fresh else "世界暂无新条目，准备休眠",
            detail=f"抓取 {len(items)} 条 · 新条目 {len(fresh)} 条",
            phase="filter",
        )
        rejected_list: list[dict[str, Any]] = []
        planner.LAST_REJECTED = []
        if fresh:
            sandbox.set_activity(
                ledger,
                "scout",
                "LLM 正在把新条目写成需求卡",
                detail=f"{len(fresh)} 条新条目 · 结合种子与功能树",
                phase="llm",
            )
            llm_budget = daily_budget(settings.state_dir, role_cap(settings, ledger, "scout"))
            calls_before = llm_budget.calls if llm_budget is not None else 0
            if tokens_exhausted(settings, ledger):
                log("[scout] daily token budget exhausted; skipping LLM requirement drafting")
                planner._record_budget_exhausted(log, ledger)
                drafts = []
            else:
                drafts = planner.generate_requirements(
                    fresh,
                    client,
                    snapshot_text=snapshot_text,
                    log=log,
                    feature_tree_text=tree_text,
                    budget=llm_budget,
                    ledger=ledger,
                )
            llm_called = True if llm_budget is None else llm_budget.calls > calls_before
            rejected_list = list(planner.LAST_REJECTED)
            for _rej in rejected_list:
                _r = ",".join(_rej.get("reasons", []))
                log(f"[scout] rejected draft: {_rej.get('title', '')} ({_r})")
            from . import draft_rewrite as _drw
            _rescued = _drw.rewrite_rejected(
                rejected_list, client, fresh,
                snapshot_text=snapshot_text, feature_tree_text=tree_text, log=log,
            )
            if _rescued:
                drafts = (drafts + _rescued)[:3]
            apply_mark_seen_policy(ledger, fresh, len(drafts), len(rejected_list))
            import difflib as _difflib

            def _norm_title(value: Any) -> str:
                return "".join(ch for ch in str(value or "").lower() if ch.isalnum())

            existing_titles = [
                _norm_title(row["title"])
                for row in ledger.rows(
                    "SELECT title FROM requirements "
                    "WHERE status NOT IN ('deployed', 'rejected') AND workspace_id = ?",
                    (_workspace.current_id(),),
                )
                if row.get("title")
            ]
            kept: list[dict[str, Any]] = []
            dropped_duplicates = 0
            for draft in drafts:
                key = _norm_title(draft.get("title"))
                if key and any(
                    _difflib.SequenceMatcher(None, key, existing).ratio() >= 0.85
                    for existing in existing_titles
                ):
                    dropped_duplicates += 1
                    continue
                kept.append(draft)
            drafts = kept
            summary["dropped_duplicates"] = dropped_duplicates
            if dropped_duplicates:
                log(f"[scout] dropped {dropped_duplicates} duplicate draft(s) against ledger")
            written = planner.write_requirement_files(drafts, settings.requirements_dir)
            for draft, path in written:
                req_id = _req_id_from_filename(path.name)
                node_id = str(draft.get("node_id") or "").strip()
                if node_id not in valid_node_ids:
                    node_id = ""
                sandbox.set_activity(
                    ledger,
                    "scout",
                    f"写入需求 {req_id}",
                    detail=draft["title"][:80] + (f" → 节点 {node_id}" if node_id else ""),
                    phase="writing",
                    req_id=req_id,
                )
                ledger.add_requirement(
                    {
                        "req_id": req_id,
                        "title": draft["title"],
                        "source": draft.get("source", ""),
                        "source_url": draft.get("source_url", ""),
                        "priority": draft.get("priority", "medium"),
                        "status": "proposed",
                        "md_path": str(path),
                        "motivation": draft.get("motivation", ""),
                        "acceptance": draft.get("acceptance", []),
                        "change_points": draft.get("change_points", []),
                        "node_id": node_id,
                    }
                )
                ledger.audit(
                    "scout",
                    "requirement_created",
                    f"requirement:{req_id}",
                    {"title": draft["title"], "source_url": draft.get("source_url", ""), "node_id": node_id},
                )
                summary["written"].append(str(path))
                summary["requirements"].append({"req_id": req_id, "title": draft["title"]})
                log(f"[scout] wrote requirement {path.name} -> ledger {req_id}")
            if not drafts:
                log("[scout] no relevant self-iteration requirements found in fresh items")
        summary["llm"] = client.snapshot() if hasattr(client, "snapshot") else {}
        summary["llm_called"] = bool(llm_called)
        if llm_budget is not None:
            summary["budget"] = llm_budget.snapshot()
        ledger.audit(
            "scout",
            "cycle_done",
            "scout:cycle",
            {
                "fetched": len(items),
                "fresh": len(fresh),
                "written": len(summary["written"]),
                "dropped_duplicates": int(summary.get("dropped_duplicates", 0) or 0),
                "llm_called": bool(llm_called),
                "budget": summary.get("budget"),
                "dropped_by_rules": len(rejected_list),
                "rejected": rejected_list,
                "injection_suspicious": int(planner.LAST_PROMPT_BUDGET.get("injection_suspicious", 0) or 0),
                "per_source": dict(getattr(world, "WORLD_SOURCE_STATS", {}) or {}),
            },
        )
        # Introspect: when world produced nothing fresh and no proposed reqs exist, try self-generated drafts.
        if summary["fresh"] == 0:
            _queue_target = runtime_settings.get_int(ledger, "scout.queue_target", DEFAULT_QUEUE_TARGET)
            _open_cnt = open_requirement_count(ledger)
            if _queue_target <= 0 or _open_cnt < effective_queue_target(ledger, _queue_target):
                _cur = time.time() if now is None else now
                _last_str = ledger.get_meta(_introspect_key(), "") or "0"
                try:
                    _last = float(_last_str)
                except ValueError:
                    _last = 0.0
                _drafts: list[dict] = []
                _intro_n = 0
                # Feature-tree introspection reads the instance seed; only meaningful
                # once a workspace has a seeded tree (self in P1; nova seeds in P2).
                from . import workspace as _workspace_mod
                _has_seed = (_workspace_mod.current().mode == "self") or (
                    Path(settings.repo_root) / "seed" / "SEED.md"
                ).is_file()
                _intro_cooldown = int(
                    runtime_settings.get_int(ledger, "scout.introspect_cooldown_seconds", INTROSPECT_COOLDOWN_SECONDS)
                )
                if _has_seed and _cur - _last >= _intro_cooldown:
                    from .introspect import build_introspect_drafts
                    try:
                        _intro_drafts = build_introspect_drafts(
                            settings.repo_root, now=_cur, ledger=ledger
                        ) or []
                    except Exception as exc:
                        summary["errors"].append(f"introspect: {type(exc).__name__}: {exc}")
                        _intro_drafts = []
                    _drafts += _intro_drafts
                    _intro_n = len(_intro_drafts)
                # Intrinsic source (world-supply plan D): deterministic mining of
                # our own ledger telemetry; fingerprints re-arm independently.
                try:
                    from . import intrinsic
                    _drafts += intrinsic.build_intrinsic_drafts(
                        ledger, settings.state_dir, now=_cur
                    ) or []
                except Exception as exc:
                    summary["errors"].append(f"intrinsic: {type(exc).__name__}: {exc}")
                if _drafts:
                    _existing = {
                        _normalize_title(r["title"]) for r in ledger.rows("SELECT title FROM requirements")
                    }
                    _drafts = [d for d in _drafts if _normalize_title(d.get("title", "")) not in _existing]
                if _drafts:
                    _written = planner.write_requirement_files(_drafts, settings.requirements_dir)
                    for _d, _p in _written:
                        _rid = _req_id_from_filename(_p.name)
                        ledger.add_requirement({
                            "req_id": _rid,
                            "title": _d["title"],
                            "source": _d.get("source", "introspect"),
                            "source_url": "",
                            "priority": _d.get("priority", "medium"),
                            "status": "proposed",
                            "md_path": str(_p),
                            "motivation": _d.get("motivation", ""),
                            "acceptance": _d.get("acceptance", []),
                            "change_points": _d.get("change_points", []),
                            "node_id": _d.get("node_id", ""),
                        })
                    if _intro_n:
                        ledger.set_meta(_introspect_key(), f"{_cur:.3f}")
                    summary["written"].extend([str(p) for _, p in _written])
                    summary["requirements"].extend([{"req_id": _req_id_from_filename(p.name), "title": d["title"]} for d, p in _written])
                    log(f"[scout] self-mined drafts produced {len(_written)} card(s) (introspect={_intro_n})")
    except Exception as exc:
        summary["errors"].append(f"{type(exc).__name__}: {exc}")
        log(f"[scout] cycle failed: {type(exc).__name__}: {exc}")
        try:
            ledger.audit("scout", "cycle_failed", "scout:cycle", {"error": str(exc)[:300]})
        except Exception:
            pass
    finally:
        if own_ledger:
            ledger.close()
    return summary


SUPPLY_TICK_SECONDS = 60
DEFAULT_QUEUE_TARGET = 4


def open_requirement_count(ledger: Ledger) -> int:
    """Queue depth for the current workspace: requirements waiting or being worked on."""
    wid = _workspace.current_id()
    rows = ledger.rows(
        "SELECT COUNT(*) AS n FROM requirements "
        "WHERE status IN ('proposed', 'building') AND workspace_id = ?",
        (wid,),
    )
    try:
        return int(rows[0]["n"] or 0)
    except Exception:
        return 0


def recent_reject_ratio(ledger: Ledger, window: int = 20) -> tuple[int, float]:
    """(reviewed_count, non-merged ratio) over the current workspace's newest reviewed tasks."""
    wid = _workspace.current_id()
    rows = ledger.rows(
        "SELECT status FROM tasks WHERE status IN ('merged', 'rejected', 'failed')"
        " AND workspace_id = ? ORDER BY id DESC LIMIT ?",
        (wid, window),
    )
    if not rows:
        return 0, 0.0
    bad = sum(1 for row in rows if str(row["status"]) != "merged")
    return len(rows), bad / len(rows)


def effective_queue_target(ledger: Ledger, target: int) -> int:
    """Feedback throttle: a high rejection ratio halves the queue target (floor 1)."""
    if target <= 1:
        return target
    reviewed, ratio = recent_reject_ratio(ledger)
    if reviewed >= 8 and ratio > 0.5:
        return max(1, target // 2)
    return target


def supply_backoff(streak: int, cap: int) -> float:
    """Sleep after an empty cycle: 60s -> 300s -> 1500s, never above `scout.interval_seconds`."""
    if streak <= 0:
        return float(SUPPLY_TICK_SECONDS)
    step = SUPPLY_TICK_SECONDS * (5 ** min(streak, 4))
    return float(min(max(SUPPLY_TICK_SECONDS, int(cap)), step))


def _normalize_title(title: str) -> str:
    return re.sub(r"[\W_]+", "", str(title or "").lower())


def get_failure_class_stats(tasks: list[dict]) -> dict[str, int]:
    """Aggregate task counts by failure_class field for closed-loop verification.

    Returns e.g. {"review_rejected": 3, "build_failed": 1}.
    Tasks without a failure_class key (or with falsy value) are skipped.
    """
    stats: dict[str, int] = {}
    for task in tasks:
        fc = task.get("failure_class")
        if not fc:
            continue
        stats[fc] = stats.get(fc, 0) + 1
    return stats


def _sleep_with_heartbeat(led: Ledger, seconds: float) -> None:
    deadline = time.time() + max(1.0, float(seconds))
    while time.time() < deadline:
        sandbox.write_heartbeat(led, "scout")
        if not runtime_settings.get_bool(led, "scout.enabled", True):
            return
        time.sleep(min(5.0, max(0.2, deadline - time.time())))


BLOCKED_REQUEUE_COUNTS_KEY = "blocked_requeue_counts"
DEFAULT_BLOCKED_REQUEUE_HOURS = 6
DEFAULT_BLOCKED_REQUEUE_MAX = 1


def _ts_age_hours(iso_ts: Any, now: float) -> float:
    """Age in hours of an ISO timestamp ("" / unparseable counts as 0)."""
    if not iso_ts:
        return 0.0
    try:
        dt = datetime.fromisoformat(str(iso_ts).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (now - dt.timestamp()) / 3600.0
    except ValueError:
        return 0.0


def requeue_stale_blocked(
    led: Ledger, *, now: float | None = None, log: Callable[[str], None] | None = None
) -> list[str]:
    """Return stale blocked requirement cards to proposed, with a bounded retry cap.

    Without this, a blocked card is a dead end of the supply line: planner only dispatches
    proposed cards, and nothing moves them back, so a dry world source plus stuck blocked
    cards starves the queue forever. Per tick Scout requeues cards idle longer than
    `requirements.blocked_requeue_hours` (0 disables), at most `requirements.blocked_requeue_max`
    times per card (counters live in Ledger meta), auditing each hop so operators can see the
    retry budget being spent. Exhausted cards need a manual unblock.
    """
    log = log or (lambda message: None)
    hours = runtime_settings.get_int(
        led, "requirements.blocked_requeue_hours", DEFAULT_BLOCKED_REQUEUE_HOURS
    )
    cap = runtime_settings.get_int(led, "requirements.blocked_requeue_max", DEFAULT_BLOCKED_REQUEUE_MAX)
    if hours <= 0 or cap <= 0:
        return []
    now = time.time() if now is None else now
    wid = _workspace.current_id()
    rows = led.rows(
        "SELECT req_id, title, updated_at FROM requirements "
        "WHERE status='blocked' AND workspace_id=? ORDER BY updated_at ASC LIMIT 20",
        (wid,),
    )
    if not rows:
        return []
    try:
        counts = json.loads(led.get_meta(BLOCKED_REQUEUE_COUNTS_KEY, "{}") or "{}")
        if not isinstance(counts, dict):
            counts = {}
    except ValueError:
        counts = {}
    requeued: list[str] = []
    for row in rows:
        req_id = str(row["req_id"])
        age = _ts_age_hours(row["updated_at"], now)
        if age <= hours:
            continue
        used = int(counts.get(req_id, 0) or 0)
        if used >= cap:
            continue
        led.set_requirement_status(req_id, "proposed")
        counts[req_id] = used + 1
        requeued.append(req_id)
        led.audit(
            "scout",
            "req_requeued",
            f"requirements:{req_id}",
            {
                "title": str(row["title"] or ""),
                "age_hours": round(age, 2),
                "retry": used + 1,
                "cap": cap,
                "threshold_hours": hours,
                "workspace_id": wid,
            },
        )
        log(f"[scout] requeued stale blocked {req_id} -> proposed (retry {used + 1}/{cap})")
    if requeued:
        try:
            led.set_meta(BLOCKED_REQUEUE_COUNTS_KEY, json.dumps(counts, ensure_ascii=False))
        except Exception:
            pass
    return requeued


def scout_forever(
    settings: Settings,
    interval: int | None = None,
    *,
    log: Callable[[str], None] | None = None,
) -> None:
    """Supply tick loop: keep `scout.queue_target` requirements open (proposed + building).

    Every tick (60s) it checks the queue depth; when the queue is full it idles, otherwise it runs
    a cycle (world cache/budget permitting, then introspect and intrinsic). It never halts on its
    own: `scout.idle_halt_seconds` defaults to 0 (off), only an operator pause sets `molt_halted`.
    """
    log = log or (lambda message: print(message, flush=True))
    interval_override = int(interval) if interval is not None else None
    proc_started = time.time()
    led = Ledger(settings.ledger_path)
    try:
        while True:
            sandbox.write_heartbeat(led, "scout")
            if not runtime_settings.get_bool(led, "scout.enabled", True):
                sandbox.set_activity(
                    led,
                    "scout",
                    "系统设置已关闭世界巡查（Scout 暂停）",
                    detail="在控制台「系统设置」中重新开启后将恢复巡查",
                    phase="paused",
                )
                time.sleep(5.0)
                continue
            cap = (
                interval_override
                if interval_override is not None
                else runtime_settings.get_int(led, "scout.interval_seconds", settings.interval_seconds)
            )
            try:
                requeue_stale_blocked(led, log=log)
            except Exception as exc:  # lifecycle cleanup must never starve the supply loop
                log(f"[scout] blocked requeue error: {exc}")
            target = runtime_settings.get_int(led, "scout.queue_target", DEFAULT_QUEUE_TARGET)
            open_now = open_requirement_count(led)
            if target > 0:
                eff_target = effective_queue_target(led, target)
                if open_now >= eff_target:
                    sandbox.set_activity(
                        led,
                        "scout",
                        f"队列已满（{open_now}/{eff_target}），待机等待开工",
                        detail="有卡被消费后自动补货；人工暂停才会停止",
                        phase="waiting",
                    )
                    _sleep_with_heartbeat(led, SUPPLY_TICK_SECONDS)
                    continue
            summary = run_cycle(settings, log=log)
            written = len(summary["written"])
            log(f"[scout] cycle done: written={written} errors={summary['errors']}")
            fresh = int(summary.get("fresh", 0) or 0)
            streak = update_idle_streak(led, fresh)
            last_fresh = update_last_fresh(led, fresh)
            halt_limit = runtime_settings.get_int(led, "scout.idle_halt_seconds", IDLE_HALT_SECONDS)
            if halt_limit > 0:
                decision = halt_decision(
                    time.time() - last_fresh, pending_work_count(led), halt_seconds=halt_limit
                )
                if decision["halt"]:
                    suppress = halt_suppression(led, proc_started)
                    if suppress:
                        log(f"[scout] idle halt suppressed: {suppress}")
                    else:
                        request_halt(led, decision["reason"])
                        log(f"[scout] idle halt requested: {decision['reason']}")
                        return
            sleep_for = float(SUPPLY_TICK_SECONDS) if written > 0 else supply_backoff(streak, cap)
            next_at = time.strftime("%H:%M:%S", time.localtime(time.time() + sleep_for))
            sandbox.set_activity(
                led,
                "scout",
                "持续供给：等待下一 tick",
                detail=(
                    f"队列 {open_now}/{max(1, target)} · 下一轮 {next_at} · "
                    f"上轮 抓取 {summary.get('fetched', 0)} 条 / 新 {fresh} 条 / 写需求 {written} 条"
                    + (f" · 空转 {streak} 轮" if streak else "")
                ),
                phase="sleeping",
            )
            log(
                f"[scout] supply sleep {int(sleep_for)}s (queue={open_now}/{target}, "
                f"written={written}, idle streak={streak}, cap={int(cap)}s)"
            )
            _sleep_with_heartbeat(led, sleep_for)
    finally:
        led.close()
