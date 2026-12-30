"""Intrinsic world source: mine Molt's own operational history for work.

Part of the world-supply plan (2026-12-29): when external sources are quiet
(budget exhausted, no new items), the loop should still generate evidence-backed
requirement drafts from its own ledger telemetry instead of idling:

- blocked requirements stagnating longer than STAGNANT_HOURS
- repeated task failures clustered by failure_class
- recurring LLM errors clustered by purpose (llm_trace)
- deploy instability (deploy_failed / deploy_regression_failed events)

Each detector emits a draft with concrete evidence (ids, counts, windows) so a
human or the steward can verify the claim from the ledger alone. Drafts are
deduplicated via a fingerprint store under `state/intrinsic_seen.json` and each
fingerprint re-fires only after REARM_SECONDS. No network, no credentials, and
no LLM call: purely deterministic mining.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SEEN_FILE_NAME = "intrinsic_seen.json"
REARM_SECONDS = 14 * 86400  # a fired fingerprint may re-arm after 14 days
MAX_DRAFTS_PER_RUN = 2
STAGNANT_HOURS = 24
FAILURE_CLUSTER_MIN = 3
LLM_ERROR_WINDOW_DAYS = 7
LLM_ERROR_MIN = 5
DEPLOY_WINDOW_DAYS = 14
DEPLOY_FAILURE_MIN = 2

_DRAFTS: dict[str, dict[str, Any]] = {}


def _seen_path(state_dir: Path) -> Path:
    from . import workspace as _workspace

    wid = _workspace.current_id()
    name = SEEN_FILE_NAME if wid == "self" else f"intrinsic_seen.{wid}.json"
    return Path(state_dir) / name


def _load_seen(state_dir: Path) -> dict[str, float]:
    try:
        raw = json.loads(_seen_path(state_dir).read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float] = {}
    for key, value in raw.items():
        try:
            out[str(key)] = float(value)
        except (TypeError, ValueError):
            continue
    return out


def _save_seen(state_dir: Path, seen: dict[str, float]) -> None:
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
        _seen_path(state_dir).write_text(
            json.dumps(seen, ensure_ascii=False), encoding="utf-8"
        )
    except Exception:
        pass


def _age_hours(iso_ts: Any, now: float) -> float:
    if not iso_ts:
        return 0.0
    try:
        dt = datetime.fromisoformat(str(iso_ts).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (now - dt.timestamp()) / 3600.0
    except Exception:
        return 0.0


def _draft(
    title: str,
    motivation: str,
    acceptance: list[str],
    change_points: list[str],
    priority: str = "medium",
) -> dict[str, Any]:
    return {
        "title": title[:80],
        "source": "intrinsic",
        "priority": priority,
        "motivation": motivation,
        "acceptance": acceptance,
        "change_points": change_points,
        "node_id": "",
    }


def detect_blocked_stagnant(ledger: Any, now: float) -> list[tuple[str, dict[str, Any]]]:
    from . import workspace as _workspace

    ws = _workspace.current_id()
    rows = ledger.rows(
        "SELECT req_id, title, updated_at FROM requirements "
        "WHERE status='blocked' AND workspace_id=? ORDER BY updated_at DESC LIMIT 20",
        (ws,),
    )
    stagnant = [r for r in rows if _age_hours(r["updated_at"], now) > STAGNANT_HOURS]
    if not stagnant:
        return []
    ids = sorted(str(r["req_id"]) for r in stagnant)
    fp = "blocked:" + ",".join(ids)
    sample = stagnant[0]
    days = _age_hours(sample["updated_at"], now) / 24.0
    draft = _draft(
        f"清理 {len(ids)} 张滞留 blocked 需求卡",
        f"需求 {', '.join(ids[:5])} 等 {len(ids)} 张卡处于 blocked 状态已超过 "
        f"{int(_age_hours(sample['updated_at'], now) // 24 * 24)} 小时（最久约 {days:.1f} 天），"
        "长期滞留会让账本状态与实际工作脱节，也使熔断/网闸的历史信号失去参考意义。",
        [
            "每张 blocked 卡都有明确处置：修复后重新置为 proposed，或给出终态（superseded/rejected）并在审计中写明理由",
            "处置完成后 requirements 表不再存在超过 7 天的 blocked 卡",
        ],
        ["逐卡复核 blocked 原因（网闸拒稿/依赖缺失/人工挂起），按原因选择修复或终态处置", "在审计事件里补记处置决定"],
        priority="medium",
    )
    return [(fp, draft)]


def detect_failure_clusters(ledger: Any, now: float) -> list[tuple[str, dict[str, Any]]]:
    from . import workspace as _workspace

    ws = _workspace.current_id()
    rows = ledger.rows(
        "SELECT COALESCE(NULLIF(failure_class,''),'(未分类)') AS cls, COUNT(*) AS n "
        "FROM tasks WHERE status IN ('failed','rejected') AND workspace_id=? GROUP BY cls ORDER BY n DESC LIMIT 5",
        (ws,),
    )
    out: list[tuple[str, dict[str, Any]]] = []
    for r in rows:
        cls, n = str(r["cls"]), int(r["n"])
        if n < FAILURE_CLUSTER_MIN:
            continue
        fp = f"failcls:{cls}:{n // FAILURE_CLUSTER_MIN}"
        titles = ledger.rows(
            "SELECT title FROM tasks WHERE status IN ('failed','rejected') AND workspace_id=? "
            "AND COALESCE(NULLIF(failure_class,''),'(未分类)')=? ORDER BY id DESC LIMIT 3",
            (ws, cls),
        )
        sample_titles = "、".join(str(t["title"])[:40] for t in titles if t["title"])
        out.append((
            fp,
            _draft(
                f"复盘失败聚类「{cls}」（{n} 次）并加固对应闸门",
                f"任务表中失败/驳回类为 {cls} 的任务已累计 {n} 次"
                + (f"，近期样例：{sample_titles}" if sample_titles else "")
                + "。同一失败类反复出现说明现有网闸/流程对该模式只能拦截、不能避免，重复产出即浪费评审与算力。",
                [
                    f"对 {cls} 聚类给出根因分析（写入 docs 或知识层）",
                    "落地至少一项预防措施（网闸前移检查、提示词约束或流程修正）",
                    "后续同类失败率可用 tasks 表 failure_class 统计验证",
                ],
                ["聚类样例任务的共性分析", "对应闸门前移或约束加固", "复盘结论沉淀为知识条目"],
                priority="medium" if cls != "(未分类)" else "low",
            ),
        ))
    return out


def detect_llm_error_clusters(ledger: Any, now: float) -> list[tuple[str, dict[str, Any]]]:
    from . import workspace as _workspace

    ws = _workspace.current_id()
    since = datetime.fromtimestamp(now - LLM_ERROR_WINDOW_DAYS * 86400, tz=timezone.utc).isoformat()
    rows = ledger.rows(
        "SELECT purpose, COUNT(*) AS n FROM llm_trace WHERE ok=0 AND ts>=? AND workspace_id=? "
        "GROUP BY purpose ORDER BY n DESC LIMIT 5",
        (since, ws),
    )
    out: list[tuple[str, dict[str, Any]]] = []
    for r in rows:
        purpose, n = str(r["purpose"]), int(r["n"])
        if n < LLM_ERROR_MIN:
            continue
        fp = f"llmerr:{purpose}:{n // LLM_ERROR_MIN}"
        err = ledger.rows(
            "SELECT error FROM llm_trace WHERE ok=0 AND purpose=? AND workspace_id=? ORDER BY id DESC LIMIT 1",
            (purpose, ws),
        )
        last_err = str(err[0]["error"])[:160] if err else ""
        out.append((
            fp,
            _draft(
                f"修复 LLM 调用在「{purpose}」上的高频错误（{n} 次/7日）",
                f"最近 {LLM_ERROR_WINDOW_DAYS} 天 llm_trace 中 purpose={purpose} 的失败调用达 {n} 次"
                + (f"，最近一次错误：{last_err}" if last_err else "")
                + "。重复的模型调用错误意味着该环节在静默消耗预算并产出降级结果。",
                [
                    "定位该 purpose 错误根因（参数、模型兼容性或输入构造）",
                    "修复后连续 24 小时该 purpose 的 llm_trace 失败率显著下降",
                ],
                ["分析 llm_trace 该 purpose 的入参预览与错误文本", "修复调用方或调整模型/参数", "补一条回归测试或观测断言"],
                priority="high",
            ),
        ))
    return out


def detect_deploy_instability(ledger: Any, now: float) -> list[tuple[str, dict[str, Any]]]:
    from . import workspace as _workspace

    if _workspace.current().deploy != "anchor":
        return []  # anchor churn only exists for the self instance
    since = datetime.fromtimestamp(now - DEPLOY_WINDOW_DAYS * 86400, tz=timezone.utc).isoformat()
    rows = ledger.rows(
        "SELECT COUNT(*) AS n FROM events WHERE action IN ('deploy_failed','deploy_regression_failed') AND ts>=?",
        (since,),
    )
    n = int(rows[0]["n"]) if rows else 0
    if n < DEPLOY_FAILURE_MIN:
        return []
    fp = f"deployfail:{n // DEPLOY_FAILURE_MIN}"
    latest = ledger.rows(
        "SELECT entity, details_json FROM events "
        "WHERE action IN ('deploy_failed','deploy_regression_failed') AND ts>=? ORDER BY id DESC LIMIT 3",
        (since,),
    )
    entities = "、".join(str(r["entity"])[:48] for r in latest)
    return [(
        fp,
        _draft(
            f"部署失败模式复盘（{DEPLOY_WINDOW_DAYS} 天内 {n} 次）",
            f"最近 {DEPLOY_WINDOW_DAYS} 天发生 {n} 次部署失败/回滚事件"
            + (f"，涉及：{entities}" if entities else "")
            + "。部署是闭环的最后一道闸，失败模式若不归纳进检查单与回归测试，同样的竞态/环境问题会持续复发。",
            [
                "归纳失败模式并更新部署 runbook 检查项",
                "至少一个失败模式获得自动化前置检查（verify_release 或锚点健康窗口）",
            ],
            ["分析 deploy_failed 事件的 details_json", "更新 docs/runbooks 对应检查项", "为可自动化的模式增加前置检查"],
            priority="medium",
        ),
    )]


DETECTORS = (
    detect_blocked_stagnant,
    detect_failure_clusters,
    detect_llm_error_clusters,
    detect_deploy_instability,
)

# Filled on each build_intrinsic_drafts() call so callers/tests can observe which
# telemetry signals were dropped by the validity filter and why.
LAST_FILTERED: list[dict[str, Any]] = []


def validate_intrinsic_draft(draft: dict[str, Any]) -> tuple[bool, str]:
    """Apply the same card-size/path/symbol rules used for LLM-generated drafts.

    Intrinsic detectors are deterministic and bypass the LLM planner, so without
    this gate they can emit oversized cards (3+ acceptance/change points) or cards
    pointing at non-writable paths like docs/, which can never pass the candidate
    sandbox and would loop through the queue forever.
    """
    from . import planner

    acceptance = [str(item).strip() for item in (draft.get("acceptance") or []) if str(item).strip()]
    change_points = [
        str(item).strip() for item in (draft.get("change_points") or []) if str(item).strip()
    ]
    if not str(draft.get("title") or "").strip() or not acceptance:
        return False, "missing_acceptance"
    reasons: list[str] = []
    if planner._size_over_limit(acceptance, change_points):
        reasons.append("size_over_limit")
    reasons.extend(planner._path_rule_reasons(acceptance, change_points, planner._frozen_basenames()))
    if reasons:
        return False, ",".join(reasons)
    if not planner.validate_draft("\n".join(acceptance + change_points)):
        detail = planner.LAST_REJECTED[-1] if planner.LAST_REJECTED else {}
        reason = str(detail.get("reason", "") or "invalid_draft")
        return False, f"invalid_path_or_symbol:{reason}"
    return True, ""


def build_intrinsic_drafts(ledger: Any, state_dir: Path, now: float | None = None) -> list[dict[str, Any]]:
    """Run all detectors; return deduplicated, validated drafts and record fingerprints.

    The caller (scout) persists the drafts through the same write path used for
    introspect cards, so injection scan / scoring / audit all apply unchanged.
    Drafts that fail the shared size/path/symbol validator are dropped and listed
    in ``LAST_FILTERED`` instead of entering the requirement queue.
    """
    now = time.time() if now is None else float(now)
    seen = _load_seen(Path(state_dir))
    fired: list[dict[str, Any]] = []
    LAST_FILTERED.clear()
    for detect in DETECTORS:
        try:
            found = detect(ledger, now)
        except Exception:
            continue
        for fp, draft in found:
            valid, filter_reason = validate_intrinsic_draft(draft)
            if not valid:
                LAST_FILTERED.append(
                    {
                        "fingerprint": fp,
                        "title": str(draft.get("title", "")),
                        "reason": filter_reason,
                    }
                )
                continue
            last = seen.get(fp)
            if last is not None and now - last < REARM_SECONDS:
                continue
            if len(fired) >= MAX_DRAFTS_PER_RUN:
                break
            seen[fp] = now
            fired.append(draft)
    # prune very old entries so the file stays small
    seen = {k: v for k, v in seen.items() if now - v < 90 * 86400}
    _save_seen(Path(state_dir), seen)
    return fired
