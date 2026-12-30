"""Deploy failure pattern checklist: structured data for known deployment issues.

Replaces docs/runbooks (path not writable) with in-code reference data.
"""

from __future__ import annotations

from typing import Any

DEPLOY_FAILURE_PATTERNS: list[dict[str, Any]] = [
    {
        "id": "race_condition",
        "description": "并发部署导致文件锁竞争或状态不一致",
        "check_method": "verify_lock_files",
    },
    {
        "id": "env_drift",
        "description": "目标环境与源环境的依赖版本或配置发生漂移",
        "check_method": "diff_manifest_hashes",
    },
]


def get_deploy_checklist() -> list[dict[str, Any]]:
    """Return the full deploy failure pattern checklist."""
    return list(DEPLOY_FAILURE_PATTERNS)
