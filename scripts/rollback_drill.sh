#!/usr/bin/env bash
# Isolated rollback drill wrapper (E3-1). See scripts/rollback_drill.py.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && (pwd -W 2>/dev/null || pwd))"
if [ -z "${PYTHON:-}" ]; then
  if [ -f "E:/Python/Python312/python" ]; then
    PYTHON="E:/Python/Python312/python"
  else
    PYTHON="python"
  fi
fi

exec "$PYTHON" "$ROOT/scripts/rollback_drill.py" "$@"
