"""Memory admission gate: quarantine recovery_case entries lacking reuse evidence."""

from __future__ import annotations

from typing import Any

from . import experience

DEFAULT_MAX_DEPLOY_COUNT = 3


def filter_injectable(
    records: list[dict[str, Any]] | None,
    max_deploy_count: int = DEFAULT_MAX_DEPLOY_COUNT,
) -> dict[str, Any]:
    """Split records into injectable / quarantined / expired.

    - recovery_case with reuse_success_count >= 1 -> injectable
    - recovery_case without reuse evidence -> quarantined (not injected)
    - quarantined entry whose deploy_count >= max_deploy_count -> expired
    - non recovery_case records pass through to injectable
    """
    injectable: list[dict[str, Any]] = []
    quarantined: list[dict[str, Any]] = []
    expired: list[dict[str, Any]] = []
    limit = int(max_deploy_count)

    for record in records or []:
        if not isinstance(record, dict):
            continue
        kind = record.get("kind")
        if kind == "episode":
            quarantined.append({"status": "quarantined", "cause": "episode_layer", "record": record})
            continue
        if kind in experience.LAYERS and experience.decay_state(record) == "expired":
            expired.append({"status": "expired", "cause": "decay_expired", "record": record})
            continue
        if kind != "recovery_case":
            if experience.decay_state(record) == "expired":
                expired.append({"status": "expired", "cause": "decay_expired", "record": record})
                continue
            injectable.append(record)
            continue
        reuse = record.get("reuse_success_count", record.get("reuse_count", 0))
        try:
            reuse_count = int(reuse or 0)
        except (TypeError, ValueError):
            reuse_count = 0
        if reuse_count >= 1:
            injectable.append(record)
            continue
        try:
            deploy_count = int(record.get("deploy_count", 0) or 0)
        except (TypeError, ValueError):
            deploy_count = 0
        if deploy_count >= limit:
            expired.append({"status": "expired", "cause": "expired", "record": record})
        else:
            quarantined.append(
                {"status": "quarantined", "cause": "no_reuse_evidence", "record": record}
            )

    return {
        "injectable": injectable,
        "quarantined": quarantined,
        "expired": expired,
        "statuses": quarantined + expired,
    }
