"""Introspect: generate self-iteration drafts from seed-state feature tree nodes."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from . import features
from . import workspace as _workspace

_PROFILE = _workspace.current()
_globs = _PROFILE.new_file_globs
_src_dir = _PROFILE.src_dir
_auto_tests = _PROFILE.auto_tests_dir


def build_introspect_drafts(
    repo_root: str | Path,
    now: float | None = None,
    limit: int = 1,
    *,
    ledger: Any = None,
) -> list[dict[str, Any]]:
    """Return <=limit drafts derived from feature-tree nodes whose status is 'seed'."""
    if now is None:
        now = time.time()
    if ledger is None:
        from .ledger import Ledger
        from .config import Settings
        _settings = Settings.load()
        ledger = Ledger(_settings.ledger_path)
    tree_nodes = features.sync(ledger, str(repo_root))
    seed_nodes = [n for n in tree_nodes if str(n.get("status", "")).lower() == "seed"]
    drafts: list[dict[str, Any]] = []
    for node in seed_nodes[:limit]:
        node_id = str(node.get("id", ""))
        node_title = str(node.get("title", "未命名"))
        node_acc = node.get("acceptance", []) or []
        motivation_text = "；".join(str(a) for a in node_acc[:2]) if node_acc else (
            f"功能树节点 {node_id} 仍处于 seed 状态，需推进到可验证阶段"
        )
        drafts.append({
            "title": f"节点缺口：{node_title}",
            "node_id": node_id,
            "source": "introspect",
            "source_url": "",
            "priority": "medium",
            "motivation": motivation_text,
            "acceptance": [
                f"为节点 {node_id} 补最小可测一步：新增 {_globs[1]} 验证该节点核心行为",
                f"节点 {node_id} 对应代码通过该测试即视为最小闭环",
            ],
            "change_points": [
                f"{_src_dir}/ 下与节点 {node_id} 相关的模块",
                f"{_auto_tests}/ 下新增测试",
            ],
        })
    return drafts
