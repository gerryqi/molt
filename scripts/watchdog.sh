#!/usr/bin/env bash
# Molt keep-alive watchdog: make sure the dashboard and the anchor are running.
# Anchor owns scout/steward/artisan; if it died the roles die with it. A human pause
# (molt_halted=1 via the console) keeps the anchor process alive, so it is never undone here.
#
# Usage: scripts/watchdog.sh            # one check (cron: * * * * *)
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 1
PY="${MOLT_PYTHON:-/opt/frida-venv/bin/python3}"
PYTHONPATH="$ROOT/src" exec 9>/tmp/molt-watchdog.lock
flock -n 9 || exit 0

if ! ps -eo cmd | grep -F "molt anchor" | grep -v grep >/dev/null; then
  PYTHONPATH="$ROOT/src" nohup "$PY" -m molt anchor >> "$ROOT/state/logs/watchdog.log" 2>&1 &
  echo "$(date -Is) restarted anchor" >> "$ROOT/state/logs/watchdog.log"
fi
if ! ps -eo cmd | grep -F "molt dashboard" | grep -v grep >/dev/null; then
  PYTHONPATH="$ROOT/src" nohup "$PY" -m molt dashboard --port 8899 >> "$ROOT/state/logs/watchdog.log" 2>&1 &
  echo "$(date -Is) restarted dashboard" >> "$ROOT/state/logs/watchdog.log"
fi
