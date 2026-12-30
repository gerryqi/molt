#!/usr/bin/env python3
"""Check the first-load JS budget of the exported console.

Parses ``web/out/index.html`` for ``/_next/static/**/*.js`` references, sums their gzip sizes and fails when
the total exceeds the budget. Skips cleanly when ``web/out`` has not been built yet.
"""

from __future__ import annotations

import gzip
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "web" / "out"
BUDGET_KB = 180
SCRIPT_REF = re.compile(r"/_next/static/[A-Za-z0-9_./\[\]-]+\.js")


def first_load_js(out_dir: str | Path = OUT_DIR, page: str = "index.html") -> dict[str, Any] | None:
    base = Path(out_dir)
    index = base / page
    if not index.is_file():
        return None
    html = index.read_text(encoding="utf-8")
    refs = sorted(set(SCRIPT_REF.findall(html)))
    total_raw = 0
    total_gzip = 0
    missing: list[str] = []
    for ref in refs:
        path = base / ref.lstrip("/")
        if not path.is_file():
            missing.append(ref)
            continue
        data = path.read_bytes()
        total_raw += len(data)
        total_gzip += len(gzip.compress(data, compresslevel=9))
    return {"files": len(refs), "raw": total_raw, "gzip": total_gzip, "missing": missing, "refs": refs}


def main() -> int:
    result = first_load_js()
    if result is None:
        print("bundle: web/out/index.html not built; skipping budget check (run npm run build in web/)")
        return 0
    gzip_kb = result["gzip"] / 1024
    raw_kb = result["raw"] / 1024
    print(f"bundle: {result['files']} JS files, raw {raw_kb:.1f} KB, gzip {gzip_kb:.1f} KB (budget {BUDGET_KB} KB)")
    if result["missing"]:
        print(f"FAIL bundle: missing referenced assets: {result['missing']}")
        return 1
    if gzip_kb > BUDGET_KB:
        print(f"FAIL bundle: first-load JS gzip {gzip_kb:.1f} KB exceeds budget {BUDGET_KB} KB")
        return 1
    print("bundle: within budget")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
