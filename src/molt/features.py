"""Feature tree: markdown node files under features/*.md are the source of truth.

Each node file carries simple `key: value` fields (id, parent, title, status, deps) and a
`## 验收标准` bullet section. `TREE.md` is a human overview; the Ledger caches a synced copy of
the nodes so dashboards and prompts can read them cheaply.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

FEATURES_DIRNAME = "features"
STATUSES = ("seed", "proposed", "building", "review", "verified", "deployed", "blocked", "rejected")


def _parse_node_file(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    fields: dict[str, str] = {}
    heading = ""
    acceptance: list[str] = []
    section = ""
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("# "):
            heading = line[2:].strip()
            continue
        if line.startswith("## "):
            section = line[3:].strip()
            continue
        if section:
            if "验收" in section:
                stripped = line.strip()
                if stripped.startswith(("- ", "* ")):
                    item = stripped[2:].strip()
                    if item:
                        acceptance.append(item)
            continue
        if ":" in line:
            key, value = line.split(":", 1)
            fields[key.strip().lower()] = value.strip()
    node_id = fields.get("id") or path.stem.split("-", 2)[0] + "-" + path.stem.split("-", 2)[1] if path.stem.count("-") >= 2 else fields.get("id") or path.stem
    deps = [d.strip() for d in re.split(r"[,，]", fields.get("deps", "")) if d.strip()]
    status = fields.get("status", "seed").lower()
    return {
        "id": node_id,
        "parent": fields.get("parent", ""),
        "title": fields.get("title") or heading or node_id,
        "status": status if status in STATUSES else "proposed",
        "deps": deps,
        "acceptance": acceptance,
        "path": str(path),
    }


def load_tree(repo_root: str | Path) -> list[dict[str, Any]]:
    root = Path(repo_root) / FEATURES_DIRNAME
    if not root.is_dir():
        return []
    nodes: list[dict[str, Any]] = []
    for path in sorted(root.glob("*.md")):
        if path.name.upper() == "TREE.MD":
            continue
        try:
            nodes.append(_parse_node_file(path))
        except Exception:
            continue
    ids = {n["id"] for n in nodes}
    for node in nodes:
        if node["parent"] and node["parent"] not in ids:
            node["parent"] = ""
    nodes.sort(key=lambda n: (n["id"], n["title"]))
    return nodes


def ordered_tree(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Depth-first order by parent/child with a `depth` field; orphans appear at depth 0."""
    children: dict[str, list[dict[str, Any]]] = {}
    for node in nodes:
        children.setdefault(node["parent"], []).append(node)
    ordered: list[dict[str, Any]] = []
    placed: set[str] = set()

    def walk(parent: str, depth: int) -> None:
        for node in sorted(children.get(parent, []), key=lambda n: n["id"]):
            if node["id"] in placed:
                continue
            placed.add(node["id"])
            item = dict(node)
            item["depth"] = depth
            ordered.append(item)
            walk(node["id"], depth + 1)

    walk("", 0)
    for node in sorted(nodes, key=lambda n: n["id"]):
        if node["id"] not in placed:
            item = dict(node)
            item["depth"] = 0
            ordered.append(item)
    return ordered


def sync(ledger: Any, repo_root: str | Path, *, workspace_id: str | None = None) -> list[dict[str, Any]]:
    nodes = load_tree(repo_root)
    ledger.sync_feature_nodes(nodes, workspace_id=workspace_id)
    return nodes


DETAIL_STATUSES = ("seed", "proposed", "building")


def tree_text(
    nodes: list[dict[str, Any]],
    empty: str = "（暂无功能树节点）",
    detail_statuses: tuple[str, ...] | None = DETAIL_STATUSES,
) -> str:
    if not nodes:
        return empty
    lines: list[str] = []
    for node in ordered_tree(nodes):
        indent = "  " * node["depth"]
        detailed = detail_statuses is None or node.get("status") in detail_statuses
        extra = f" | 验收: {'; '.join(node['acceptance'])}" if detailed and node.get("acceptance") else ""
        lines.append(f"{indent}- {node['id']} [{node['status']}] {node['title']}{extra}")
    return "\n".join(lines)
