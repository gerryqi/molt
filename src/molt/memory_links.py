"""Memory causality links: record provenance edges and query lineage."""

from __future__ import annotations

import time
from typing import Any


def _ensure_table(conn: Any) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS knowledge_links ("
        "src_id TEXT NOT NULL, dst_id TEXT NOT NULL, relation TEXT NOT NULL, "
        "created_at TEXT NOT NULL, UNIQUE(src_id, dst_id, relation))"
    )
    conn.commit()


def record_link(conn: Any, src_id: str, dst_id: str, relation: str) -> bool:
    """Insert one directed edge; duplicate (src,dst,relation) calls are idempotent."""
    _ensure_table(conn)
    created_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    cur = conn.execute(
        "INSERT OR IGNORE INTO knowledge_links (src_id, dst_id, relation, created_at) "
        "VALUES (?, ?, ?, ?)",
        (str(src_id), str(dst_id), str(relation), created_at),
    )
    conn.commit()
    return bool(getattr(cur, "rowcount", 0))


def lineage(conn: Any, node_id: str) -> list[dict[str, Any]]:
    """Upstream and downstream edges touching node_id; unknown id -> []."""
    _ensure_table(conn)
    target = str(node_id)
    rows = conn.execute(
        "SELECT src_id, dst_id, relation, created_at FROM knowledge_links "
        "WHERE src_id = ? OR dst_id = ? ORDER BY created_at, rowid",
        (target, target),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for src, dst, relation, created_at in rows:
        base = {"src_id": str(src), "dst_id": str(dst),
                "relation": str(relation), "created_at": str(created_at)}
        if str(src) == target:
            out.append({**base, "direction": "out", "peer_id": str(dst)})
        if str(dst) == target:
            out.append({**base, "direction": "in", "peer_id": str(src)})
    return out
