# Molt — Self-Evolving AI Agent Framework (RSI)

English | [简体中文](README.zh-CN.md)

**Molt** is an open-source **self-evolving AI agent framework** for **recursive self-improvement (RSI)**. Starting from a seed and a shared knowledge base, autonomous LLM agents research arXiv/GitHub, plan requirements, write and test code, review changes, deploy verified versions, and roll back failures — while humans stay in control through explicit verification gates. The same loop can evolve Molt itself or **incubate new agent-built projects (Nova)** from a seed.

Keywords: self-evolving agents · recursive self-improvement (RSI) · autonomous coding agent · LLM orchestration · multi-agent systems · agentic AI · project incubation · Python · FastAPI · Next.js

Current version: **1.6.1**. See [CHANGELOG.md](CHANGELOG.md) and [docs/MILESTONES.md](docs/MILESTONES.md).

![Molt web console — self-evolution requirement queue](docs/assets/molt-console-requirements.png)

## Install

One-command setup (Linux / macOS / Git Bash on Windows):

```bash
./install.sh          # create .venv, install Molt + dashboard extra, copy .env.example -> .env
./install.sh --dev    # also install dev tooling (ruff, mypy)
./install.sh --web    # also build the Next.js console into web/out (Node.js >= 20.9)
```

Environment overrides: `MOLT_PYTHON` (interpreter), `MOLT_VENV` (virtualenv path), `MOLT_PIP_INDEX_URL` (pip index, defaults to the Tsinghua PyPI mirror). You can also follow the manual quickstart below.

## Roles

| Role | Process | What it does |
|---|---|---|
| **Scout** | `python -m molt scout` | Polls arXiv / GitHub (read-only), dedupes via `seen`, asks the LLM for requirement cards, filters them (size gate, source check, dedupe) and requests an idle halt when the world is quiet. |
| **Steward** | `python -m molt steward` | Picks proposed requirements, splits oversized ones, creates tasks, reviews finished work (re-runs tests + LLM verdict), merges passing branches, tags a version and requests deployment. |
| **Artisan** | `python -m molt artisan` | Leases tasks, edits whitelisted source files in a git worktree with the LLM, adds tests under `tests/auto/`, runs the test suite, commits the branch. |
| **Anchor** | `python -m molt anchor` | Fixed supervisor. Runs the three roles from immutable version snapshots, watches heartbeats, switches versions on `pending_version`, rolls back when a new version is unhealthy, and handles idle halt / wake-up probes. |
| **Dashboard** | `python -m molt dashboard` | Console (static Next.js export + `/api/v1/*`, `/api/ready`, `/health`) served with FastAPI; signed-in write actions include seed editing, Steward chat, loop start/stop, rollback and user/menu management. |

The **Ledger** (`state/ledger.sqlite`, WAL) stores requirements, tasks (with leases), artifacts,
knowledge, a hash-chained `events` audit log, seen ids, seeds, feature nodes and meta
(active/previous/pending versions, heartbeats, role activity, idle-halt state).

## Features

- **Self-evolving loop**: Scout → Steward → Artisan → Anchor, driven by LLM planning, autonomous code generation, test execution and review.
- **Verification-first self-modification**: frozen kernel, sandboxed candidate edits, red-line checks, hidden audit gates and deployment snapshots with automatic rollback.
- **Recursive self-improvement (RSI)**: every merged change becomes a versioned snapshot; the next cycle can build on it.
- **Project incubation (Nova)**: seed a new project and let the same loop grow, review, deploy and graduate it.
- **Auditable by design**: a hash-chained SQLite Ledger records requirements, tasks, artifacts, knowledge, events and heartbeats.
- **Bilingual web console**: Next.js + FastAPI dashboard with zh-CN/en i18n, role controls, version rollback and hot settings.
- **Minimal footprint**: the core runs on the Python standard library; the dashboard adds FastAPI and Next.js.

## Use cases

- Autonomous coding agent and LLM agent framework experiments
- Recursive self-improvement (RSI) research and safe self-modifying systems
- Multi-agent orchestration, evaluation and verification testbeds
- Bootstrapping small software projects from a human seed (incubation)

## Quickstart

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple \
    -e ".[dashboard,dev]"          # Linux/macOS: .venv/bin/python
cp .env.example .env               # fill MOLT_LLM_API_KEY (and GITHUB_TOKEN to lift rate limits)

# supervised loop (all four roles)
PYTHONPATH=src python -m molt anchor

# one-off commands
PYTHONPATH=src python -m molt scout --once --json
PYTHONPATH=src .venv/Scripts/python -m molt dashboard --port 8899
```

Notes:
- Core (everything except the dashboard) uses the standard library only; roles can run on any Python >= 3.11.
- The dashboard requires the `dashboard` extra (fastapi + uvicorn) — use the project `.venv`.
- Version rollouts are driven by Anchor; a developer hotfix goes through `sandbox.snapshot_src()` + the
  `pending_version` / `pending_previous` meta keys (see `docs/`).

## Development tasks

`scripts/tasks.py` is the single entry point (stdlib only):

```bash
python scripts/tasks.py list
python scripts/tasks.py ci          # compile + tests + tests/auto + ruff + i18n + web-bundle + mypy + audit + redline
python scripts/tasks.py test
python scripts/tasks.py test-auto
python scripts/tasks.py lint
python scripts/tasks.py i18n        # web i18n dictionaries: key parity + literal key coverage
python scripts/tasks.py typecheck
python scripts/tasks.py audit       # verifies the ledger hash chain
python scripts/tasks.py redline     # frozen kernel / budget / whitelist / deploy-gate guards
python scripts/tasks.py web-build   # optional: npm ci (npmmirror) + typecheck + next build -> web/out
python scripts/tasks.py web-lint    # optional: ESLint (flat config)
python scripts/tasks.py web-test    # optional: vitest + Testing Library + MSW
python scripts/tasks.py web-e2e     # optional: Playwright e2e on system Chrome (stub server + fixtures)
python scripts/tasks.py web-ci      # optional: web-lint + web-test + typecheck + build + bundle + e2e
```

## Layout

```
src/molt/            kernels & roles (config, llm, ledger, world, planner, scout, steward, artisan, anchor,
                     sandbox, dashboard, features, seed, sizing, hidden_audit, heldout, ab_eval, budget,
                     recovery_store, revision_proposer, verdict_evidence, verifier_guard, memory_gate, ...)
tests/               unit tests (43)          tests/auto/   candidate-written tests (115)
scripts/             tasks.py (task runner), redline_check.py (red-line guard)
seed/                human seed (SEED.md)
features/            feature tree (F-001..F-010 + TREE.md)
requirements/        requirement cards (REQ-*.md)
docs/                Chinese design docs: architecture diagram, ARTEX-borrow plan, engineering plan, MILESTONES
state/               runtime (git-ignored): ledger.sqlite, versions/<tag>/src, artifacts, logs, worktrees
web/                 Next.js console (zh-CN default, en optional); static export in web/out served by the dashboard
```

## Tests

```bash
PYTHONPATH=src python -m unittest discover -s tests          # 43 tests
PYTHONPATH=src python -m unittest discover -s tests/auto     # 115 tests (candidate-written)
```

## FAQ

### What is a self-evolving AI agent?
A self-evolving AI agent is an LLM-driven system that can improve its own code or behaviour in a closed loop: it discovers or receives goals, plans work, writes and tests code, reviews the result, deploys it, and learns from failures — with human-defined safety and verification gates.

### What is recursive self-improvement (RSI)?
Recursive self-improvement (RSI) is the process where a system's improvements are themselves produced by the system and then become the basis for the next round of improvements. Molt implements RSI with versioned snapshots, verification gates, regression baselines and rollback so every iteration is auditable and reversible.

### How is Molt different from AutoGPT, CrewAI, or OpenHands?
Molt is not a general-purpose chat-agent builder. It is a closed-loop **self-evolving coding and incubation framework** focused on safely modifying its own repository and shipping verified versions: frozen kernel boundaries, sandboxed worktrees, hidden audit gates, regression guards, deployment snapshots, rollback and a hash-chained ledger are built into the loop.

### Can Molt build new projects from a seed?
Yes. The Nova incubation mode seeds a fresh workspace with a goal, runs the same Scout/Steward/Artisan loop on that workspace, and graduates the project when its acceptance tests pass.

### What stack does Molt use?
Python 3.11+ (standard library core), FastAPI, SQLite (WAL), Next.js/React/TypeScript for the web console, and any OpenAI-compatible JSON LLM endpoint.

### Is Molt open source?
Yes, Molt is released under the MIT License.

## Red lines

- `src/molt/{ledger,steward,artisan,anchor,config,llm,sandbox}.py` are **frozen**: candidate patches can never edit them.
- Candidates may only edit `scout.py`, `planner.py`, `world.py`, `__main__.py`, new `src/molt/*.py` files and `tests/auto/test_*.py`.
- Budgets: <= 3 files and <= 200 changed lines per candidate; forbidden literals (subprocess / socket / eval / shutil / api_key / ...).
- The hidden audit deploy gate rejects weakened assertions and skipped tests; `scripts/redline_check.py` checks the invariants in CI.

## Web console

The console lives in `web/` (Next.js App Router, static export). `npm run build` writes
`web/out`, which the dashboard serves at `/` (with SPA fallback and JSON 404 for unknown `/api/*`; a missing
export returns 503 `console_not_built`). The legacy inline HTML page, `MOLT_UI=legacy` and `/api/state` were
removed in F2-3; read data comes from `/api/v1/*`.

Console sign-in (1.1.0): initial admin account is `admin` with default password `admin123` (override with `MOLT_ADMIN_PASSWORD`; change it from the account menu). Signed-in operators can edit the seed online (Steward reviews it and updates the requirement card / dispatches a task), chat with Steward, start/stop the RSI loop and roll a version back; admins can also manage users and menus and open **System Settings** (Scout poll interval/idle halt threshold and feature switches stored in the Ledger, applied hot). Every write is audited.
See [web/README.md](web/README.md) for dev commands (npm registry pinned to npmmirror in `web/.npmrc`).
Quality gates: ESLint, vitest + MSW against redacted fixtures (`python scripts/export_web_fixtures.py`), Playwright e2e with axe
(light + dark) and a first-load JS gzip budget (`scripts/check_bundle.py`, 180 KB).

## Conventions and releases

- Code, comments, log messages and git commits are written in **English**; design/process docs under `docs/` and requirement cards are written in **Chinese**; this README and CHANGELOG are **bilingual (English default)**.
- Releases are deliberate: version bumps follow SemVer and must update the CHANGELOG (both languages) and `docs/MILESTONES.md` after the full `ci` gate passes. Deployment tags (`v-REQ-*-tN`) are not product releases.
- All dependency downloads use domestic (China) mirrors (PyPI tuna, npmmirror, hf-mirror, gh-proxy).
- Full rules: [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## License

[MIT](LICENSE) © 2026 Gerryqi

