#!/usr/bin/env python3
"""Validate the web i18n dictionaries (stdlib only).

Checks:
  1. every language file exists and parses as a flat JSON object of non-empty strings
  2. all languages define exactly the same key set (zh-CN is the source of truth, default language)
  3. every literal ``t("...")`` key used in web/src exists in the dictionaries
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
I18N_DIR = ROOT / "web" / "src" / "i18n"
SOURCE_DIR = ROOT / "web" / "src"
LANGUAGES = (("zh-CN", "zh-CN.json"), ("en", "en.json"))
DEFAULT_LANGUAGE = "zh-CN"
T_CALL = re.compile(r"""\bt\(\s*["']([A-Za-z0-9_.-]+)["']""")


def main() -> int:
    problems: list[str] = []
    dicts: dict[str, dict[str, str]] = {}
    for lang, filename in LANGUAGES:
        path = I18N_DIR / filename
        if not path.is_file():
            problems.append(f"missing dictionary file: {path}")
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            problems.append(f"{filename}: invalid JSON: {exc}")
            continue
        if not isinstance(data, dict):
            problems.append(f"{filename}: top level must be a JSON object")
            continue
        bad = sorted(k for k, v in data.items() if not isinstance(v, str) or not v.strip())
        if bad:
            problems.append(f"{filename}: empty or non-string values for {bad}")
        dicts[lang] = {k: v for k, v in data.items() if isinstance(v, str)}

    if DEFAULT_LANGUAGE in dicts:
        base = set(dicts[DEFAULT_LANGUAGE])
        for lang, _ in LANGUAGES:
            if lang == DEFAULT_LANGUAGE or lang not in dicts:
                continue
            keys = set(dicts[lang])
            missing = sorted(base - keys)
            extra = sorted(keys - base)
            if missing:
                problems.append(f"{lang}: missing keys (present in {DEFAULT_LANGUAGE}): {missing}")
            if extra:
                problems.append(f"{lang}: extra keys (absent from {DEFAULT_LANGUAGE}): {extra}")

        used: dict[str, set[str]] = {}
        for path in sorted(SOURCE_DIR.rglob("*")):
            if path.suffix not in (".ts", ".tsx") or path.name == "index.tsx" and path.parent == I18N_DIR:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for key in T_CALL.findall(text):
                used.setdefault(key, set()).add(str(path.relative_to(ROOT)))
        unknown = sorted(k for k in used if k not in base)
        if unknown:
            details = ", ".join(f"{k} ({', '.join(sorted(used[k]))})" for k in unknown)
            problems.append(f"literal t() keys missing from dictionaries: {details}")
        print(f"i18n: {len(base)} keys x {len([k for k in dicts])} languages, {len(used)} literal keys used in web/src")
    else:
        problems.append(f"default language {DEFAULT_LANGUAGE} dictionary unavailable")

    if problems:
        for problem in problems:
            print(f"FAIL {problem}")
        return 1
    print("i18n: dictionaries aligned")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
