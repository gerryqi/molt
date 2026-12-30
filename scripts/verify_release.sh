#!/usr/bin/env bash
# Release verification gate for Molt (E3-1).
#
# Steps: tests (scripts/tasks.py ci incl. secret-hygiene) -> ledger audit chain -> redline guard
#        -> secret hygiene -> MILESTONES<->ledger consistency -> doctor (READY)
#        -> active snapshot + regression baseline cache -> product version / CHANGELOG consistency.
#
# Usage:
#   scripts/verify_release.sh [--version X.Y.Z] [--snapshot TAG] [--skip-ci] [--skip-counts] [--skip-live]
#
# --version   require the product version (pyproject / molt.__version__ / PRODUCT_VERSION) to equal X.Y.Z
# --snapshot  verify a specific version snapshot tag (default: ledger active_version)
# --skip-ci   skip the full `scripts/tasks.py ci` run (audit/redline/doctor/snapshot/version still checked)
# --skip-counts  treat the local ledger as a sandbox ledger: skip MILESTONES §0 counts and active-version checks
# --skip-live    skip the doctor gate (the loop/heartbeats are not running on this machine)
#
# Exit code 0 means every gate passed; non-zero lists the failing steps.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && (pwd -W 2>/dev/null || pwd))"
cd "$ROOT" || exit 1

if [ -z "${PYTHON:-}" ]; then
  if [ -f "E:/Python/Python312/python" ]; then
    PYTHON="E:/Python/Python312/python"
  else
    PYTHON="python"
  fi
fi

VERSION=""
SNAPSHOT=""
SKIP_CI=0
SKIP_COUNTS=0
SKIP_LIVE=0
while [ $# -gt 0 ]; do
  case "$1" in
    --version) VERSION="${2:-}"; shift 2 ;;
    --snapshot) SNAPSHOT="${2:-}"; shift 2 ;;
    --skip-ci) SKIP_CI=1; shift ;;
    --skip-counts) SKIP_COUNTS=1; shift ;;
    --skip-live) SKIP_LIVE=1; shift ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "verify-release: unknown argument: $1" >&2; exit 2 ;;
  esac
done

FAIL=0
step() { printf '[verify-release] %-10s %s\n' "$1" "$2"; }
verdict() { # name exit_code detail
  if [ "$2" -eq 0 ]; then
    step "$1" "PASS  $3"
  else
    step "$1" "FAIL  $3"
    FAIL=$((FAIL + 1))
  fi
}

echo "[verify-release] repo=$ROOT python=$PYTHON"

# 1) tests / ci gate
if [ "$SKIP_CI" -eq 1 ]; then
  step "ci" "SKIP  (--skip-ci)"
else
  LOG="$(mktemp)"
  "$PYTHON" scripts/tasks.py ci >"$LOG" 2>&1
  RC=$?
  if [ "$RC" -ne 0 ]; then
    echo "----- ci output (tail) -----"
    tail -n 30 "$LOG"
    echo "----------------------------"
  fi
  rm -f "$LOG"
  verdict "ci" "$RC" "scripts/tasks.py ci (compile/test/test-auto/lint/i18n/web-bundle/typecheck/audit/redline/secret-hygiene)"
fi

# 2) ledger audit chain
AUDIT_OUT="$(PYTHONPATH=src "$PYTHON" -c 'from molt.config import Settings; from molt.ledger import Ledger; led = Ledger(Settings.load().ledger_path); ok = led.verify_audit(); events = led.rows("SELECT COUNT(*) AS n FROM events")[0]["n"]; schema = led.conn.execute("PRAGMA user_version").fetchone()[0]; led.close(); print(f"audit_ok={str(ok).lower()} events={events} schema={schema}"); raise SystemExit(0 if ok else 1)' 2>&1)"
RC=$?
verdict "audit_ok" "$RC" "$AUDIT_OUT"

# 3) red-line guard
REDLINE_OUT="$("$PYTHON" scripts/redline_check.py 2>&1)"
RC=$?
if [ "$RC" -eq 0 ]; then
  verdict "redline" 0 "$(printf '%s\n' "$REDLINE_OUT" | tail -n 1)"
else
  printf '%s\n' "$REDLINE_OUT" | tail -n 20
  verdict "redline" 1 "scripts/redline_check.py failed"
fi

# 3b) secret hygiene (repo/state/ledger + .env tracked/ignored)
SECRET_OUT="$("$PYTHON" scripts/secret_hygiene.py 2>&1)"
RC=$?
if [ "$RC" -eq 0 ]; then
  verdict "secrets" 0 "$(printf '%s\n' "$SECRET_OUT" | tail -n 1)"
else
  printf '%s\n' "$SECRET_OUT" | tail -n 20
  verdict "secrets" 1 "scripts/secret_hygiene.py reported violations"
fi

# 3c) MILESTONES.md <-> live ledger numbers and structure (B-09)
MILESTONE_ARGS=()
if [ "$SKIP_COUNTS" -eq 1 ]; then MILESTONE_ARGS+=(--skip-counts); fi
MILESTONE_OUT="$(PYTHONPATH=src "$PYTHON" scripts/verify_milestones.py "${MILESTONE_ARGS[@]}" 2>&1)"
RC=$?
if [ "$RC" -eq 0 ]; then
  verdict "milestones" 0 "$(printf '%s\n' "$MILESTONE_OUT" | tail -n 1)"
else
  printf '%s\n' "$MILESTONE_OUT" | tail -n 20
  verdict "milestones" 1 "scripts/verify_milestones.py reported mismatches"
fi

# 4) doctor readiness (requires the live loop + dashboard to be healthy)
if [ "$SKIP_LIVE" -eq 1 ]; then
  verdict "doctor" 0 "SKIP (--skip-live: loop/heartbeats not running here)"
else
  DOCTOR_OUT="$(PYTHONPATH=src "$PYTHON" -m molt doctor 2>&1)"
  RC=$?
  verdict "doctor" "$RC" "$(printf '%s\n' "$DOCTOR_OUT" | tail -n 1)"
fi

# 5) active snapshot + baseline cache
SNAP_OUT="$(PYTHONPATH=src "$PYTHON" - "$SNAPSHOT" <<'PY' 2>&1
import sys
from pathlib import Path

from molt import sandbox
from molt.config import Settings
from molt.ledger import Ledger

wanted = sys.argv[1].strip() if len(sys.argv) > 1 else ""
settings = Settings.load()
led = Ledger(settings.ledger_path)
try:
    active = led.get_meta("active_version", "")
    previous = led.get_meta("previous_version", "")
finally:
    led.close()
target = wanted or active
problems = []
if not target:
    problems.append("no active_version recorded")
src = sandbox.version_src(Path(settings.repo_root), target or "v0")
snapshot_ok = (src / "molt" / "__init__.py").is_file()
safe = (target or "").replace("/", "-").replace("\\", "-").replace(":", "-")
baseline = Path(settings.state_dir) / "baselines" / f"{safe}.json"
baseline_ok = baseline.is_file()
if not snapshot_ok:
    problems.append(f"snapshot missing: {src}")
if not baseline_ok:
    problems.append(f"baseline cache missing: {baseline}")
print(
    f"tag={target or '-'} active={active or '-'} previous={previous or '-'} "
    f"snapshot={'ok' if snapshot_ok else 'missing'} baseline={'ok' if baseline_ok else 'missing'}"
)
if problems:
    print("errors: " + "; ".join(problems), file=sys.stderr)
    raise SystemExit(1)
if wanted and wanted != active:
    print(f"note: requested snapshot {wanted} differs from active {active} (snapshot itself verified)")
PY
)"
RC=$?
verdict "snapshot" "$RC" "$SNAP_OUT"

# 6) product version + CHANGELOG consistency
VER_OUT="$(PYTHONPATH=src "$PYTHON" - "$VERSION" <<'PY' 2>&1
import sys
import tomllib
from pathlib import Path

import molt
from molt.summary import PRODUCT_VERSION

root = Path(".")
project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
version = str(project["project"]["version"])
versions = (version, str(molt.__version__), str(PRODUCT_VERSION))
wanted = sys.argv[1].strip() if len(sys.argv) > 1 else ""
problems = []
if len(set(versions)) != 1:
    problems.append(f"version mismatch: pyproject={versions[0]} __version__={versions[1]} PRODUCT_VERSION={versions[2]}")
if wanted and version != wanted:
    problems.append(f"requested version {wanted} != pyproject {version}")
en = (root / "CHANGELOG.md").read_text(encoding="utf-8")[:8000]
zh = (root / "CHANGELOG.zh-CN.md").read_text(encoding="utf-8")[:8000]
if "## [Unreleased]" not in en and f"## [{version}]" not in en:
    problems.append("CHANGELOG.md lacks an [Unreleased] or version section")
if "## [未发布]" not in zh and f"## [{version}]" not in zh:
    problems.append("CHANGELOG.zh-CN.md lacks an [未发布] or version section")
print(f"version={version} changelog=en+zh ok")
if problems:
    print("; ".join(problems), file=sys.stderr)
    raise SystemExit(1)
PY
)"
RC=$?
verdict "version" "$RC" "$VER_OUT"

echo
if [ "$FAIL" -ne 0 ]; then
  echo "verify-release: FAILED ($FAIL step(s) failed)" >&2
  exit 1
fi
echo "verify-release: OK ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
exit 0
