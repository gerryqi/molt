#!/usr/bin/env bash
# Molt installer: create a virtualenv, install Molt, prepare .env.
#
# Usage:
#   ./install.sh           core + dashboard extra (FastAPI/uvicorn)
#   ./install.sh --dev     include dev tooling (ruff, mypy)
#   ./install.sh --web     also build the Next.js console into web/out
#
# Environment overrides:
#   MOLT_PYTHON            Python interpreter to use (default: auto-detect >= 3.11)
#   MOLT_VENV              virtualenv path (default: ./.venv)
#   MOLT_PIP_INDEX_URL     pip index URL (default: Tsinghua PyPI mirror)

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

WITH_DEV=0
WITH_WEB=0

usage() {
  cat <<'EOF'
Usage: ./install.sh [options]

Options:
  --dev       install development tooling too (ruff, mypy)
  --web       build the Next.js web console into web/out (requires Node >= 20.9)
  -h, --help  show this help

Environment:
  MOLT_PYTHON         Python interpreter (default: auto-detect Python >= 3.11)
  MOLT_VENV           virtualenv path (default: ./.venv)
  MOLT_PIP_INDEX_URL  pip index URL (default: https://pypi.tuna.tsinghua.edu.cn/simple)
EOF
}

say() { printf '==> %s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

for arg in "$@"; do
  case "$arg" in
    --dev) WITH_DEV=1 ;;
    --web) WITH_WEB=1 ;;
    -h|--help) usage; exit 0 ;;
    *) printf 'error: unknown option: %s\n\n' "$arg" >&2; usage >&2; exit 2 ;;
  esac
done

find_python() {
  local cand
  for cand in python3.13 python3.12 python3.11 python3 python; do
    if command -v "$cand" >/dev/null 2>&1 \
      && "$cand" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; then
      command -v "$cand"
      return 0
    fi
  done
  return 1
}

if [ -n "${MOLT_PYTHON:-}" ]; then
  command -v "$MOLT_PYTHON" >/dev/null 2>&1 || die "MOLT_PYTHON not found: $MOLT_PYTHON"
  "$MOLT_PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' \
    || die "MOLT_PYTHON must be Python >= 3.11"
  PYBIN="$(command -v "$MOLT_PYTHON")"
else
  PYBIN="$(find_python)" || die "Python >= 3.11 is required (install python3.11+ and re-run)"
fi

VENV="${MOLT_VENV:-$ROOT/.venv}"
INDEX_URL="${MOLT_PIP_INDEX_URL:-${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}}"

say "Using $("$PYBIN" --version 2>&1) at $PYBIN"
say "Creating virtualenv at $VENV"
"$PYBIN" -m venv "$VENV" || die "failed to create virtualenv (on Debian/Ubuntu install python3-venv)"

if [ -x "$VENV/bin/python" ]; then
  VPY="$VENV/bin/python"
elif [ -x "$VENV/Scripts/python.exe" ]; then
  VPY="$VENV/Scripts/python.exe"
else
  die "virtualenv created but no python interpreter found under $VENV"
fi

EXTRAS="dashboard"
if [ "$WITH_DEV" -eq 1 ]; then
  EXTRAS="dashboard,dev"
fi

say "Installing Molt with extras [$EXTRAS] from $INDEX_URL"
"$VPY" -m pip install --disable-pip-version-check --no-input -i "$INDEX_URL" -e ".[$EXTRAS]"

ENV_CREATED=0
if [ ! -f "$ROOT/.env" ]; then
  cp "$ROOT/.env.example" "$ROOT/.env"
  ENV_CREATED=1
  say "Created .env from .env.example"
fi

if [ "$WITH_WEB" -eq 1 ]; then
  command -v npm >/dev/null 2>&1 || die "--web requires Node.js >= 20.9 and npm"
  if command -v node >/dev/null 2>&1; then
    node -e 'const v=process.versions.node.split(".").map(Number); process.exit((v[0]>20||(v[0]===20&&v[1]>=9))?0:1)' \
      || die "--web requires Node.js >= 20.9"
  fi
  say "Building web console (npm ci + npm run build)"
  (cd "$ROOT/web" && npm ci --no-audit --no-fund && npm run build)
fi

VERSION="$("$VPY" -c 'import molt; print(molt.__version__)' 2>/dev/null || echo unknown)"
say "Molt $VERSION installed"

cat <<EOF

Next steps:
  1. Edit $ROOT/.env and set MOLT_LLM_BASE_URL, MOLT_LLM_MODEL and MOLT_LLM_API_KEY.
  2. Run the CLI with:
       $VPY -m molt doctor
       $VPY -m molt --help
EOF

if [ "$ENV_CREATED" -eq 1 ]; then
  printf '  (.env was created from .env.example — add your LLM credentials before starting the loop.)\n'
fi

if [ -f "$ROOT/web/out/index.html" ]; then
  printf '  3. Start the dashboard:\n       %s -m molt dashboard --port 8899\n' "$VPY"
else
  printf '  3. Web console is not built yet. Run ./install.sh --web, or build manually:\n'
  printf '       cd web && npm ci && npm run build\n'
fi
