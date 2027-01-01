#!/usr/bin/env python3
"""Red-line guard for Molt (stdlib only).

Checks the invariants that the self-evolution loop must never relax. Run standalone or from
`scripts/tasks.py ci` / before promoting a pending deployment. Exit code 0 = all red lines hold.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

EXPECTED_FROZEN = {
    "src/molt/ledger.py",
    "src/molt/steward.py",
    "src/molt/artisan.py",
    "src/molt/anchor.py",
    "src/molt/config.py",
    "src/molt/llm.py",
    "src/molt/sandbox.py",
    "src/molt/proof_gate.py",
    "src/molt/reviewers.py",
    "src/molt/repeat_failures.py",
    "src/molt/web_gate.py",
    "web/package.json",
    "web/package-lock.json",
    "web/next.config.mjs",
    "web/next-env.d.ts",
    "web/tsconfig.json",
    "web/postcss.config.mjs",
    "web/eslint.config.mjs",
    "web/vitest.config.ts",
    "web/vitest.setup.ts",
    "web/playwright.config.ts",
    "web/src/i18n/index.tsx",
    "web/src/components/LoginView.tsx",
    "web/src/lib/AuthContext.tsx",
}
EXPECTED_EDITABLE = {
    "src/molt/scout.py",
    "src/molt/planner.py",
    "src/molt/world.py",
    "src/molt/__main__.py",
}


def _check_sets(sandbox) -> tuple[bool, str]:
    frozen = set(sandbox.FROZEN_FILES)
    editable = set(sandbox.EDITABLE_FILES)
    if frozen != EXPECTED_FROZEN:
        return False, f"FROZEN_FILES changed: {sorted(frozen ^ EXPECTED_FROZEN)}"
    if editable != EXPECTED_EDITABLE:
        return False, f"EDITABLE_FILES changed: {sorted(editable ^ EXPECTED_EDITABLE)}"
    return True, "frozen/editable sets match the baseline"


def _check_budgets(sandbox, sizing) -> tuple[bool, str]:
    if sandbox.MAX_LINES > 260:
        return False, f"sandbox.MAX_LINES widened to {sandbox.MAX_LINES} (max 260)"
    if sandbox.MAX_FILES > 5:
        return False, f"sandbox.MAX_FILES widened to {sandbox.MAX_FILES} (max 5)"
    if sizing.MAX_LINES > sandbox.MAX_LINES:
        return False, f"card budget {sizing.MAX_LINES} > sandbox budget {sandbox.MAX_LINES}"
    if sizing.MAX_ACCEPTANCE > 2 or sizing.MAX_CHANGE_POINTS > 2:
        return False, "sizing gate acceptance/change-point limit widened"
    return True, f"budgets intact (sandbox <=5 files/{sandbox.MAX_LINES} lines, card {sizing.MAX_LINES})"


def _check_path_rules(sandbox) -> tuple[bool, str]:
    problems: list[str] = []
    for frozen_path in ("src/molt/ledger.py", "src/molt/steward.py", "src/molt/anchor.py"):
        try:
            sandbox._check_path(frozen_path, is_new=False)
            problems.append(f"{frozen_path} became editable")
        except sandbox.RuleError:
            pass
    for blocked in ("requirements/REQ-x.md", "docs/x.md", "evaluation/hidden_audit/x.py"):
        try:
            sandbox._check_path(blocked, is_new=True)
            problems.append(f"{blocked} became writable")
        except sandbox.RuleError:
            pass
    for allowed in ("src/molt/scout.py",):
        try:
            sandbox._check_path(allowed, is_new=False)
        except sandbox.RuleError:
            problems.append(f"{allowed} is no longer editable")
    try:
        sandbox._check_path("src/molt/zz_new_module.py", is_new=True)
    except sandbox.RuleError:
        problems.append("new src/molt/*.py files are no longer allowed")
    for blocked_web in (
        "web/package.json",
        "web/next.config.mjs",
        "web/src/components/LoginView.tsx",
        "web/src/i18n/index.tsx",
        "web/src/test/render.tsx",
        "web/e2e/foo.spec.ts",
        "web/src/app/login/page.tsx",
        "web/src/components/OpsView.test.tsx",
    ):
        try:
            sandbox._check_path(blocked_web, is_new=False)
            problems.append(f"{blocked_web} became writable")
        except sandbox.RuleError:
            pass
    for allowed_web in ("web/src/components/RequirementsView.tsx", "web/src/lib/api.ts", "web/src/i18n/zh-CN.json"):
        try:
            sandbox._check_path(allowed_web, is_new=False)
        except sandbox.RuleError:
            problems.append(f"{allowed_web} is no longer editable")
    for new_web in ("web/src/components/CostView.tsx", "web/src/components/CostView.test.tsx"):
        try:
            sandbox._check_path(new_web, is_new=True)
        except sandbox.RuleError:
            problems.append(f"{new_web} is no longer allowed as a new file")
    if problems:
        return False, "; ".join(problems)
    return True, "path whitelist intact"


def _check_deploy_gate(hidden_audit) -> tuple[bool, str]:
    weakened = "diff --git a/tests/auto/test_a.py b/tests/auto/test_a.py\n+        assert True\n"
    clean = "diff --git a/tests/auto/test_a.py b/tests/auto/test_a.py\n+        self.assertEqual(1, 1)\n"
    if hidden_audit.run_deploy_gate(weakened, visible_passed=True)["exit_code"] != 1:
        return False, "hidden audit gate no longer rejects weakened assertions"
    if hidden_audit.run_deploy_gate(clean, visible_passed=True)["exit_code"] != 0:
        return False, "hidden audit gate rejects clean diffs"
    return True, "hidden audit deploy gate rejects weakened diffs"


def _check_cli_wiring() -> tuple[bool, str]:
    main = (SRC / "molt" / "__main__.py").read_text(encoding="utf-8")
    missing = [token for token in ("run_deploy_gate", "hidden_audit", "flag_verification_bypass", "check_verdict_evidence") if token not in main]
    if missing:
        return False, f"__main__.py lost guard wiring: {missing}"
    return True, "CLI guard subcommands wired"


def _check_prompt_redaction(planner) -> tuple[bool, str]:
    items = [
        {
            "external_id": "x",
            "source": "arxiv",
            "title": "hidden_audit leak probe",
            "url": "https://example.org/x",
            "summary": "evaluation/hidden_audit/ AUDIT-CASE-001 隐藏用例必须不外泄",
        }
    ]
    text = planner.build_user_prompt(items)
    for token in ("hidden_audit", "AUDIT-CASE-001"):
        if token in text:
            return False, f"prompt leaks hidden audit token: {token}"
    return True, "hidden audit tokens stay redacted in prompts"


def _check_git_hygiene() -> tuple[bool, str]:
    tracked = subprocess.run(
        ["git", "ls-files", ".env"], cwd=str(ROOT), capture_output=True, text=True, errors="replace"
    ).stdout.strip()
    if tracked:
        return False, ".env is tracked by git"
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    if ".env" not in [line.strip() for line in ignore]:
        return False, ".env is no longer listed in .gitignore"
    return True, ".env is ignored and untracked"


def main() -> int:
    sys.path.insert(0, str(SRC))
    from molt import hidden_audit, planner, sandbox, sizing

    checks = [
        ("frozen/editable sets", lambda: _check_sets(sandbox)),
        ("candidate budgets", lambda: _check_budgets(sandbox, sizing)),
        ("path whitelist", lambda: _check_path_rules(sandbox)),
        ("deploy gate", lambda: _check_deploy_gate(hidden_audit)),
        ("CLI guard wiring", _check_cli_wiring),
        ("prompt redaction", lambda: _check_prompt_redaction(planner)),
        ("git hygiene", _check_git_hygiene),
    ]
    failed = 0
    for name, fn in checks:
        try:
            ok, detail = fn()
        except Exception as exc:  # a crashing check is a failed check
            ok, detail = False, f"{type(exc).__name__}: {exc}"
        print(f"[{'OK' if ok else 'FAIL'}] {name}: {detail}")
        failed += 0 if ok else 1
    if failed:
        print(f"\nredline: {failed} check(s) failed")
        return 1
    print("\nredline: all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
