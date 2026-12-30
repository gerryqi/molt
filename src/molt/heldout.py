"""Isolated held-out clean evaluation set definitions.

自我修改流程（scout/planner/world）的读写路径集合不得包含 HELDOUT_ROOT 前缀；
自评可显式切换到 held-out 评测集，且不影响主基准清单。
"""

from __future__ import annotations

import copy
from typing import Any

HELDOUT_ROOT = "heldout"
HELDOUT_CONFIG = "heldout_eval_manifest"
MAIN_CONFIG = "main_eval_manifest"

# 自我修改流程需要排除的 held-out 路径前缀。
EXCLUDED_PATH_PREFIXES = (HELDOUT_ROOT, HELDOUT_ROOT + "/")

_MAIN_MANIFEST: dict[str, Any] = {
    "config": MAIN_CONFIG,
    "root": "",
    "heldout": False,
    "entries": [],
}

_HELDOUT_MANIFEST: dict[str, Any] = {
    "config": HELDOUT_CONFIG,
    "root": HELDOUT_ROOT,
    "heldout": True,
    "entries": [],
}


def is_heldout_path(path: str) -> bool:
    """Return True when `path` lives inside the isolated held-out directory."""
    normalized = str(path or "").replace("\\", "/").strip()
    while normalized.startswith("./"):
        normalized = normalized[2:]
    if not normalized:
        return False
    lowered = normalized.lower()
    root = HELDOUT_ROOT.lower()
    return lowered == root or lowered.startswith(root + "/")


def eval_manifest(use_heldout: bool = False) -> dict[str, Any]:
    """Return an independent eval manifest; switching never mutates the main baseline."""
    source = _HELDOUT_MANIFEST if use_heldout else _MAIN_MANIFEST
    return copy.deepcopy(source)
