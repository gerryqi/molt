#!/usr/bin/env python3
"""Secret hygiene CLI (B-10): scan repo, state dir and Ledger for credentials and leaked .env files.

Usage: python scripts/secret_hygiene.py [--repo .] [--ledger state/ledger.sqlite] [--state state] [--json]
Exit code 0 = clean; 1 = violations listed.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from molt import secret_hygiene  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Secret hygiene checks (B-10)")
    parser.add_argument("--repo", default=str(ROOT))
    parser.add_argument("--ledger", default=str(ROOT / "state" / "ledger.sqlite"))
    parser.add_argument("--state", default=str(ROOT / "state"))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    result = secret_hygiene.scan_all(args.repo, args.ledger, args.state)
    if args.json:
        print(secret_hygiene.to_json(result))
    elif result["ok"]:
        print(
            f"secret-hygiene: OK (files={result['checked_files']} ledger_violations=0 "
            "state_violations=0 .env ignored+untracked)"
        )
    else:
        print("secret-hygiene: FAILED")
        for violation in result["violations"]:
            print(f"- {violation}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
