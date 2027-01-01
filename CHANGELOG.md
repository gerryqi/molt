# Changelog

All notable changes to Molt are documented in this file. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).
Chinese version: [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)

## [Unreleased]

## [1.7.0] - 2027-01-01

### Added
- New failure class `gate_rejected`: rejections coming from the deterministic gates (diff guard, proof gate,
  web gate, second opinion, acceptance precheck) are no longer folded into `review_rejected`.
- Task detail now lists the gate evidence recorded for that task (proof gate, web gate, second opinion)
  and the summary exposes 7-day per-gate ran/rejected counters.
- The self-evolution loop can now change the web console (components, lib, app routes, i18n dictionaries) behind
  static i18n/CJK/test-shape gates, an optional node gate (lint, typecheck, vitest, next build, first-load budget)
  and a base-fail proof for new web tests; console config, auth pages, existing tests and e2e stay frozen, and the
  built export is published to web/out after merge.
- Behavior proof gate: a test the loop adds under the auto-test directory must fail on the base commit
  before it can support a merge; a test that already passes on base is rejected as no proof, and
  git/environment failures skip the gate instead of blocking the merge.
- Independent second-opinion review: a satisfied first verdict is cross-checked by a separate reviewer
  focused on safety and maintainability; an unavailable reviewer or an exhausted budget never blocks a merge.
- Repeated-failure dispatch hints: when the same failure class repeats inside a week, the next task
  brief carries a fixed countermeasure line (informational only, never a gate).
- arXiv RSS listing source `fetch_arxiv_rss`: fetches `https://rss.arxiv.org/rss/cs.AI` without
  spending search-API quota, normalizes `external_id` to `arxiv:<base-id>`, caps summaries at 1200
  chars, records source errors without raising, and is merged into `collect_world` (deduped by
  external id) whenever arXiv is enabled.
- Cross-batch title dedupe now excludes `deployed` and `rejected` requirements (and is scoped to
  the current workspace), so completed features no longer block new similar drafts while in-flight
  proposed/building titles are still filtered.
- `__main__.check_gate` lazy wrapper keeps the existing auto gate tests patchable while
  preserving the no-eager-planner-import invariant for workspace profile selection.
- `install.sh`: one-command local installer (auto-detects Python >= 3.11, creates a virtualenv,
  installs Molt with the dashboard extra and optional `--dev`/`--web` flags, prepares `.env`, and
  prints next steps); README install section updated.
- Graduated incubating workspaces can be reopened for more incubation (workshop Start button on
  graduated rows -> `workshop.start` -> `nova.reopen`, clearing the stop flag/heartbeat and
  auditing `nova_reopened`), so operator feed and new inspiration can drive another round.

### Fixed
- Artisan commit subjects are now English ASCII summaries built from requirement/task ids and
  changed file paths (`artisan: REQ-... task N - update ...`), even when requirement titles are
  Chinese, keeping private/public git history English.
- Scout queue-depth, reject-ratio and pending-work counters are now workspace-scoped, so archived
  or incubated workspaces can no longer keep the self loop out of idle halt or distort its queue
  throttle.
- Intrinsic telemetry drafts now pass the same size/path/symbol validation as LLM drafts before
  entering the requirement queue; oversized review cards or cards targeting non-writable paths
  (for example docs/) are dropped and reported via `intrinsic.LAST_FILTERED`.
- Incubation end-to-end fixes: nova planner drafts may declare new `src/<pkg>/` modules and
  new functions (validated against profile patterns instead of host symbols); operator-fed items
  stay queued until seen (durable supply across rejected passes); nova profile uses `tests/` as its
  auto-test dir with editable/new-pattern source paths, artisan prompt examples allow source + test
  new files and fall back to existing project sources; verifier diff guard recognises the profile's
  auto-test dir; regression guard (host anchor baseline) is skipped for incubating instances and
  baseline files are workspace-keyed; seed-scope migrations tolerate legacy DBs missing tables.
- Workshop pause of an incubated workspace now takes effect immediately (alive requires status
  `incubating`, pause clears the namespaced heartbeat/activity, and the supervisor heartbeat thread
  and sleep loop stop on the pause flag/status change); re-arming cannot spawn a second supervisor
  while the previous one is still finishing a pass.
- Instance seed display/versions: seeds without a header report `mode=nova` and `workspace=<id>`;
  historical duplicate seed rows were deduplicated/renumbered per workspace; the seed version table
  shows the workspace column.
- Operator feed in a workspace's seed tab now targets that workspace's feed inbox (and audit event
  workspace); source-tab crawl cycles, seen counts and arXiv cursors are per workspace.
- Event list actor counts, and audit events emitted by workspace actions (workshop start/pause/
  update/delete/spawn, sources update, feed, seed review, nova status changes), are attributed to
  the target workspace.
- Workspace detail tabs are now truly workspace-scoped: requirement/task status chip counts and
  knowledge kind counts no longer show host totals, seed versions are recorded and listed per
  workspace (seed table migrated to a composite `(workspace_id, version)` key), the feature-tree
  cache is isolated per workspace (syncing an instance no longer wipes the host cache), and
  instance versions show the project's Git commit/tag history instead of empty snapshots.
- Seed editing inside an instance workspace now writes its seed version, requirement card, task
  and audit events under that workspace instead of the host.
- Host/incubation mutex: operator pause and mutex halts are now sticky in Anchor (no auto-resume on
  pending work / world probe), pending work is counted per workspace, and Anchor no longer starts
  roles at boot while halted — pausing the host in the workshop now really stops self-evolution while
  an incubation runs.
- Incubation heartbeat: `molt nova run/supervise` now selects `MOLT_WORKSPACE` before any role
  module freezes its profile (lazy `planner` import in `__main__`, reordered nova setup), the
  supervisor keeps a 5s heartbeat thread running across passes/sleep, and heartbeat/activity keys
  follow the live workspace; the supervisor also refuses to start with a stale frozen profile.
- Incubation supervisor no longer treats `molt_halted` (host pause / mutex) as a reason to sleep.
- Workshop re-arming an `incubating` workspace still enforces the mutex (pauses self when needed).
- Saving world sources invalidates that workspace's world cache so new sources apply on the next fetch.
- Workshop lifecycle fixes: `DELETE /api/v1/workspaces/{id}` now archives incubating instances too
  (stopping their supervisor) and archived workspaces no longer linger in the workshop list;
  the Nova master switch (`nova.enabled`) is enforced consistently by workshop start, supervisor
  spawn and the incubation loop (and surfaced in the workshop UI) so the settings toggle and
  workshop controls can no longer disagree.
- Console: the workshop "new incubation" and "edit" forms now share one modal dialog instead of
  inline sections at the bottom of the page.

### Added
- Editable world sources: per-workspace GitHub watchlist / arXiv queries can be edited from the
  Sources page (`PATCH /api/v1/sources`, stored in `state/world_sources.json`, audited) and are
  applied hot by Scout's next world fetch.

## [1.6.1] - 2026-12-30

### Fixed
- **Workspace isolation in incubation** (`molt nova` supervisor): incubation passes now honour the
  `scout.enabled / steward.enabled / artisan.enabled` runtime switches — pausing a role can no longer be
  bypassed by an instance supervisor running that role's logic in-process (skipped stages are reported as
  `skipped_by_switch` in the pass summary).
- `experience.promote_pending` and `_key_filter` scan knowledge with a `workspace_id` filter: an instance
  steward can no longer promote the host's episodes into lessons (and vice versa).
- Scout idle-tracking meta keys (`scout_idle_streak`, `scout_last_fresh_ts`) are workspace-namespaced for
  non-self workspaces (self keeps the bare keys); the role-detail API reads them per workspace.
- Regression guard: structured runner replaces `-v` text parsing (missing-key false alarms), fork-point
  filtering, and test-output trimming anchored to real failure lines only.
- Merge flow: fall back from ff-only to a normal merge (abort on conflict) when the base moved forward.
- Budget semantics: `0` means unlimited again (was treated as zero available); frontend shows `∞`.
- Steward no longer re-reports `promoted` for existing lessons every 2s; all three steward LLM call
  classes now count against the daily budget (`llm.daily_budget`, default 120).

### Added
- **Failure pre-gate family**: `guard.py` failure-pattern rule library, `review_gate` / `failure_review`
  clustering modules, planner `pre_gate_check` wired into task dispatch (`__main__.py`), world
  `failure_class` statistics & knowledge entries, deploy failure checklist and anchor health-window
  pre-checks, `verify_release` pre-check function integrated into the planner flow.
- **Scout 24h continuous supply**: queue-watermark tick loop, idle auto-halt off by default, scout budget
  reservation, dedupe & rejection-rate backoff, watchdog hook; introspect cooldown is now a runtime
  setting (default 1h) and intrinsic clustering includes rejected cards (stall threshold 48h → 24h).
- Knowledge staleness marking: silent rotting of harmful entries is now flagged; seed & feature tree
  refreshed for the 1.6.x reality (F-011…F-019), F-008 creator mode formally vetoed into the nova path.

### Perf
- Artisan prompts assembled by relevance (-64% input tokens) with a per-day token budget; prompt trimming
  P1+P2, deterministic dispatch, short repair context, `by_purpose` accounting in budget summary.

### Tests
- Main suite 321 / auto 328 (incl. 6 new workspace-isolation contract tests); `verify_release` eight gates
  and a rollback drill recorded for 1.6.1.

## [1.6.0] - 2026-12-29

### Added
- **Workshop (工坊) console**: one list for every evolution instance — the host (`self`) and incubated
  projects — with kind/status badges, heartbeats, today's LLM usage, last event and start/pause/edit/delete.
  Replaces the old `/nova` page (which now redirects to `/workshop`); the 13 flat menu entries collapse to
  four: **Workshop · Events · Settings · Ops** (retired menu keys are disabled on upgrade).
- `workshop.py` lifecycle module: `list_workspaces`, `start`, `pause`, `update`, `delete` (soft = archive),
  `detail` (per-workspace seed/sources/roles/features/versions payloads), `budget`, `scoped_settings`.
- **Mutex + parallel limit**: starting the host pauses every incubating instance and starting an incubating
  instance pauses the host (both directions audited); incubating instances may run in parallel up to
  `workshop.max_incubating` (default 2). Launching a new incubation seeds it **paused** so it never steals
  the host slot silently.
- New REST surface: `GET /api/v1/workspaces`, `GET /api/v1/workspaces/{id}/detail`,
  `POST /api/v1/workspaces/{id}/start|pause`, `PATCH /api/v1/workspaces/{id}`, `DELETE /api/v1/workspaces/{id}`.
- Workspace detail page `/w?id=<ws>&tab=<tab>` with 10 tabs (overview, seed, sources, roles, requirements,
  features, knowledge, tasks, versions, events) — the data tabs are scoped by `workspace=`.
- `workspace=` filter on `GET /api/v1/requirements|tasks|knowledge|events`; `GET/POST /api/v1/seed` accept
  `workspace=` so each workspace edits its own SEED.md.
- Per-instance `llm_quota` (registry override) and shared-pool division: when several incubating instances
  run the effective quota is `min(own, global daily pool ÷ running)`.

### Changed
- Permissions: host loop control (`/api/v1/control`) and host rollback (`/api/v1/versions/rollback`) are
  **admin only**; workshop start/pause/update = operator; delete/archive = admin.
- Old 9 top-level routes (`/`, `/seed`, `/sources`, `/roles`, `/requirements`, `/features`, `/knowledge`,
  `/tasks`, `/versions`) now redirect to `/w?id=self&tab=…`; `/` redirects to `/workshop`.
- `nova.instances()` also reports the `nova` supervisor heartbeat.

### Tests
- `tests/test_workshop.py` (list/mutex/limit/CRUD/detail/budget/quota), `tests/test_workshop_api.py`
  (viewer/operator/admin permission matrix), 279 tests total.

## [1.5.0] - 2026-12-29

### Added
- Nova incubation mode (P1–P4): a `WorkspaceProfile` abstraction (`workspace.py` + `state/workspaces.json`
  registry, `MOLT_WORKSPACE` process selection) turns every pipeline stage (sandbox, planner, scout, steward,
  artisan, introspect) from "host = Molt" hardcoding into per-instance data; the shared ledger gains a
  `workspace_id` column on requirements/tasks/knowledge/seen/llm_trace (migrations 009–010), so N projects
  evolve side by side on one control plane with one audit chain.
- `molt nova seed|list|run|supervise|graduate|archive|resume|stop` CLI and a console incubation-farm page
  (`/nova`): seeding validates a seed card, creates an independent git repo under `D:/AI/nova/<slug>` with
  scaffolding, and registers the profile; the page lists progress, open tasks, HEAD, heartbeats and today's
  LLM usage per instance, with role-tiered actions (list: any login, seed/stop/feed/resume: operator+,
  graduate/archive: admin only).
- Incubation governance: `nova.enabled` master switch (default off), per-instance daily LLM quota
  (`nova.daily_llm_calls_per_instance`) and consecutive-failure breaker (`nova.max_consecutive_failures`) —
  a tripped instance auto-pauses with a breaker badge and reason in the console and can be re-armed with
  resume (the failure streak is re-anchored so old incidents do not re-pause it); graduation runs the
  instance acceptance suite, writes a `GRADUATION.md` handover report, tags the release and removes the
  instance from the loop.
- Intrinsic signals (blocked stagnation, failure clusters, LLM error clusters) are scoped per workspace, and
  nova drafts use the `REQN-` requirement prefix, so instances mine their own ledger without cross-talk.

### Fixed
- Migration drift (schema 10): databases that were stamped `user_version=9` before migration 009 gained its
  `llm_trace` entry never received the `workspace_id` column there — nova trace inserts failed silently and
  the console `/api/v1/nova` returned 500. Migration 010 repairs such databases idempotently.
- `llm_trace` insert placeholder count (13→14) after the P2 column addition, and the nova scaffold bootstrap
  import path (`describe()` lives in the instance package, not the repo root), both of which broke the
  graduation acceptance run.

## [1.4.0] - 2026-12-29

### Added
- Introspection requirement cards: when world discovery stays idle beyond the threshold and the ledger has no
  pending work, scout drafts candidate requirement cards from seed feature-tree nodes that no later requirement
  references (per-node cooldown, daily cap, audit trail, LLM trace with its own purpose), so a supply drought no
  longer stalls the evolution loop.
- Creator mode minimal loop (F-008): `world.py` adds a `World` container and a `make_world(mode, seed_dir)`
  factory; `mode="creator"` writes to an isolated `seed_dir/creator` with its own empty `ledger.jsonl`, while
  other modes keep using the seed directory unchanged.

### Changed
- Tidied self-evolved code merged by the loop (`introspect.py`, auto-suite imports): unused imports removed so
  the lint gate passes on merged loop code.

### Fixed
- Idle-halt vs deploy-window race: a halt requested while a snapshot deploy is pending or within 90 s of
  process start is suppressed with a log line (`scout.halt_suppression`, +3 unit tests). This race was the root
  cause of the first `v-REQ-20261229-0531-1-t103` deploy failure (budget-drained world => halt on the very
  first cycle after restart => anchor health window timeout => rollback).
- Requirement `REQ-20261229-0531-1` stayed `blocked` after the failed first attempt; marked `deployed` with an
  audit event once the redeploy `v-REQ-20261229-0531-1-t103-2` passed (deploy_ok #714).

## [1.3.0] - 2026-12-29

### Added
- LLM round tracing (schema v8 adds `llm_trace`): every model call is recorded with role, task, purpose,
  model, tokens, elapsed time, success/error and sanitized input/output previews (400 chars, secret-redacted;
  capped at 5000 rows). Hooks live in `llm.py` (`role=`/`trace=`/`bind(task_id=)`/`purpose=`) and are wired
  for scout, steward, artisan, planner and console chat.
- ARTEX-style role detail page: pinned header with vitals cards (heartbeat, activity phase, restarts, tasks;
  scout adds the idle streak) and URL-synced tabs Overview / Trace / Work items / Log. The trace tab lists
  rounds grouped per task (LLM calls plus related audit events) with token/latency/outcome chips, expandable
  previews, and task-filter chips (`?task=` stays in the URL); the log tab tails `state/logs/<role>.log`
  (last 256 KB).
- Task detail "execution process" timeline: the task's LLM rounds and audit events in one merged view.
- Console endpoints: `GET /api/v1/role`, `/api/v1/role/log`, `/api/v1/role/trace` (supports `task=`),
  `/api/v1/tasks/{id}/trace`, and `tasks?role=` filtering.
- Versions console: clicking a version name opens a changelog modal sourced from `CHANGELOG.zh-CN.md`, with
  fallback to ledger deploy events for deploy tags without a changelog entry.
- World-discovery refinements (self-evolved loop tasks): scout rejection reasons are logged per item,
  rejected items get a bounded re-check instead of being burned once, `fetch_arxiv` rotates queries to align
  with the daily quota, and single-acceptance-criteria drafts are auto-completed with test items rather than
  dropped. Eight optimization requirement cards document the funnel.

### Changed
- Steward review and artisan candidate calls bind their task id, so trace rows group under the owning task;
  task-linked audit rows join the task group in the trace tab.

### Fixed
- LLM gateway compatibility: on HTTP 400, gateway-unsupported parameters (e.g. `temperature` rejected by the
  auto router) are stripped and the call retried once.
- `useUrlParams` keeps multiple component instances in sync via a global event, so clicking a role row
  updates the page reliably.

## [1.2.0] - 2026-12-24

### Added
- System Settings page and menu entry (`系统设置 / System Settings`, placed before Ops) with API
  `GET/PUT /api/v1/settings` and `POST /api/v1/settings/reset`: logged-in users can view, admins can update
  or reset overrides; validation, range checks and audit events (`settings_updated`, `settings_reset`).
- Scout cadence settings stored in the Ledger (schema v7 adds `settings` table): `scout.interval_seconds`
  (60–86400, default 7200, presets 15m/30m/1h/2h/6h/12h/24h) and `scout.idle_halt_seconds`
  (3600–604800, default 86400). Precedence: console override > env/.env > default.
- Feature switches: `scout.enabled`, `sources.arxiv.enabled`, `sources.github.enabled`, `steward.enabled`,
  `artisan.enabled`, `experience.enabled`, `injection_scan.enabled`, `seed_auto_review.enabled`,
  `chat_llm.enabled`. Safety gates (audit chain, verify_release, redline, secret hygiene, W-07 regression
  guard, frozen kernel) are intentionally not toggleable.
- Hot reload: Scout re-reads the interval/switch at slice-sleep checkpoints (no restart needed); Steward,
  Artisan, experience, injection scan, seed review and chat read switches at loop boundaries.

### Changed
- Console navigation now ends with System Settings then Ops; the account menu links admins to System
  Settings. README/CHANGELOG/docs updated; web unit tests (25) and Playwright (10) cover the new page.

## [1.1.0] - 2026-12-24

### Added
- Rebranded the console as **Molt Creator - Recursive Self-Improvement System (RSI)** with the new overview
  description, brand-led footer (`产品 · API · 账本 · 服务器时间`) and menu order: Overview, Seed, World Sources,
  Roles, Requirements, Feature Tree, Knowledge, Tasks, Versions, Events (Ops last).
- Console authentication and administration (schema v6 adds `users`, `sessions`, `menus`, `chat_messages`):
  login page, cookie sessions, initial `admin` account (default password `admin123`, override with
  `MOLT_ADMIN_PASSWORD`), account menu (change password / users / menus / logout), user CRUD with role guards
  and menu management (order, labels, enable/disable, CRUD); all write endpoints require a signed-in
  operator/admin and are audited.
- Seed online editing: `POST /api/v1/seed` saves `seed/SEED.md`, records a seed version, then calls Steward to
  create or update the seed requirement card and dispatch a task when nothing is in flight.
- Steward chat drawer (`/api/v1/chat`): human requirements/corrections with optional requirement-card creation
  (LLM when configured, deterministic fallback otherwise).
- Overview start/stop RSI buttons (`POST /api/v1/control`) backed by the Anchor idle-halt meta flags, and a
  rollback button per version (`POST /api/v1/versions/rollback`).
- Versions list now shows the release time (`released_at` derived from `deploy_ok` events).
- Requirements detail is now a modal dialog with optimized layout (URL deep links and Escape/close preserved).
- Self-evolution release metadata: Artisan commit messages include the requirement/task feature title, Steward
  creates annotated deployment tags with the feature description and records it in `deploy_requested` audit.

### Changed
- Footer and docs/UI read-only wording updated now that writes are available behind authentication; README
  intro now describes Molt Creator as an RSI framework (bilingual).
- Console E2E adds navigation/account-menu, seed editing and versions rollback scenarios; web unit tests cover
  seed editing, release time/rollback and loop controls.

### Removed
- Legacy inline dashboard removed (F2-3, breaking for the next major release): `src/molt/dashboard.py` no
  longer embeds the old HTML page, `collect_state()`, the `MOLT_UI=legacy` switch or `/api/state`. The
  console is served exclusively from the static `web/out` export (missing export returns 503
  `console_not_built`); unknown `/api/*` paths return JSON 404.

## [1.0.0] - 2026-12-24

### Added
- Proposal state machine (B-05): split proposals are guarded by a CAS-guarded state machine with DB-level
  single-flight (partial unique index), cooldown, generation cap and rollback rules — only the current active
  promoted proposal can be rolled back and a rolled-back proposal does not consume a generation.
  Steward claims proposals when splitting oversized requirements, Anchor promotes on deploy_ok and closes on
  deploy failure, and refused claims leave `proposal_refused` audit events.
- Three-layer experience memory (B-06): episodes (single failure traces) are never injected; lessons require
  at least two independent evidence ids or an operator source; workflows require four; episodes sharing a key
  auto-promote, contradictory settled knowledge lands in a conflict queue, and expired/decayed lessons stop
  being injected. The knowledge API/console shows layer, decay and conflict badges.
- Budget semantics and source budgets (B-07): the LLM budget exposes `end_reason`/snapshot, persists across
  restarts, distinguishes `budget_exhausted` from failures in logs/audit/console, and Artisan requeues budget
  exhaustion without counting an attempt; Scout LLM calls are counted in `cycle_done`; arXiv/GitHub request
  quotas and persisted 429 cooldowns share one source-budget view on the overview page.
- Internal eval prefixes (B-08): `rsi-eval-` / `evolution-eval-` items, drafts, requirements, tasks and
  knowledge writes are excluded across Scout/Planner/Steward/experience so eval runs cannot feed proposals
  back into the loop.
- Release/MILESTONES verification (B-09): `scripts/verify_milestones.py` compares MILESTONES §0 counts,
  active version, schema version and audit flag against the live Ledger and is wired into
  `verify_release.sh`; secret hygiene (B-10) adds credential redaction on Ledger audit writes plus repo /
  state / ledger scans (`scripts/secret_hygiene.py`) as a CI gate and release gate.
- Scout polls the world every 2 hours by default (`MOLT_SCOUT_INTERVAL_SECONDS=7200`); idle backoff never
  shortens below the configured base interval.
- Engineering baseline: single task runner (`scripts/tasks.py` with `compile`, `test`, `test-auto`, `lint`,
  `typecheck`, `audit`, `redline`, `ci`), a red-line guard (`scripts/redline_check.py`), an environment
  template (`.env.example`), and complete `pyproject` metadata with optional `dashboard` / `dev` extras plus
  the `molt` console script.
- Ledger schema versioning: `PRAGMA user_version` with numbered, idempotent migrations; the `tasks` table gains
  a `failure_class` column for deterministic failure attribution.
- Bilingual README (`README.md` / `README.zh-CN.md`), bilingual CHANGELOG, and development conventions
  (`docs/开发规范.md`).
- Milestones ledger (`docs/MILESTONES.md`) as the single progress source of truth.
- Operations tooling: `molt backup` (verified `VACUUM INTO` snapshot, prunes old backups), `molt restore`
  (refuses a broken hash chain, keeps a pre-restore safety copy) and `molt retention` (dry-run by default;
  prunes old version snapshots, artifacts and worktrees of finished tasks and old backups while protecting
  active/previous/pending versions).
- Readiness: `molt doctor` and the dashboard `GET /api/ready` endpoint (HTTP 503 when not ready) share one
  check set — state dir writable, ledger integrity / writability / schema / audit chain, active snapshot,
  role heartbeats (optional while the loop is idle-halted) and free disk space. `GET /api/health` reports
  service name and schema version.
- Single-instance Anchor: `state/anchor.lock` records pid, start time and host; a second Anchor exits, stale
  locks are taken over, and SIGINT/SIGTERM trigger a graceful shutdown that stops all roles, writes a
  `shutdown` audit event and releases the lock.
- Structured role logs: every role line carries ISO timestamp, level and role, and Anchor rotates daily log
  files at startup (rotated files kept for 14 days).
- Console API: `GET /api/v1/summary` (compact status feed under 4 KB with `schema_version`, `ETag` and
  `If-None-Match` 304 support; volatile time fields are excluded from the ETag signature), optional dev CORS
  (`MOLT_DEV_CORS=1`), and static console hosting — with `MOLT_UI=next` (default) the dashboard serves the
  exported `web/out` bundle at `/` with SPA fallback, `MOLT_UI=legacy` keeps the inline HTML page; unknown
  `/api/*` paths return a JSON 404.
- Next.js console (F0): `web/` App Router static-export console with an overview page (version card, audit and
  connection badges, idle-halt / deploy-failure banners, live role cards, ledger counts, recent events,
  read-only notice), light/dark theme toggle (light default) and zh-CN/en language toggle (zh-CN default).
  All copy goes through the `t(key)` dictionaries; `scripts/check_i18n.py` (part of `tasks.py ci`) verifies
  key-set parity and that every literal `t("...")` key exists. `tasks.py` gains `i18n` and `web-build`
  (npm ci from the npmmirror registry, typecheck, static export).
- Console pages and paginated API (F1): read-only endpoints under `/api/v1` for requirements (filters, search,
  paging, detail with card markdown, linked tasks and events), tasks (list, detail, artifact text reader with
  path confinement), events (cursor paging via `before_id` / `after_id`, actor/action/entity filters), features,
  seed, versions, knowledge and sources; ten console pages (overview, roles, requirements, tasks, events,
  features, seed, versions, knowledge, sources) with URL query state for filters, paging and detail panels,
  cursor-based event stream with expandable JSON details, artifact viewer, and translated event action labels.
  The console no longer calls `/api/state`; the legacy endpoint remains only for `MOLT_UI=legacy`.
- Ops page and API (F2-2): `GET /api/v1/ops` exposes the same readiness checks as `molt doctor` / `/api/ready`
  (`ready`, `failed`, `warnings`, per-check level/required/detail); the console `/ops` page renders readiness,
  failed/warning banners and the full check table; task `failure_class` is shown in the task detail.
- Web quality gates (F2-1): redacted fixture exporter (`scripts/export_web_fixtures.py` → `web/src/test/fixtures`),
  vitest + Testing Library + MSW unit tests, ESLint flat config, Playwright e2e (six Chrome scenarios, including
  an axe scan with zero serious/critical issues in light and dark themes), and a first-load JS gzip budget check
  (`scripts/check_bundle.py`, 180 KB; wired into `tasks.py ci` as `web-bundle`, which skips when `web/out` is not
  built). `tasks.py` adds `web-lint`, `web-test`, `web-e2e`, `web-bundle`, `web-ci`. Theme contrast fixes:
  darker muted text in the light theme and an accent-contrast token so active chips stay legible in dark mode.
- Kernel wiring (P2): Steward review now asks for evidence quotes and verifies them verbatim against the task
  artifacts (`check_verdict_evidence`), so a satisfied verdict with a fabricated quote is rejected; the shared
  daily LLM budget (`MOLT_LLM_BUDGET_MAX`, default 60 calls per UTC day) is consumed by Scout (`planner`) and
  Artisan — exhaustion records a `budget_exhausted` event and requeues the task without counting an attempt;
  Artisan memory injection now runs through the admission gate, version revalidation, count/char caps and
  test-code stripping (`src/molt/prompt_budget.py`), records `used_knowledge`/`derived_from` lineage edges, and
  `planner.generate_requirements` trims historical knowledge examples and logs how many were dropped.
- Prompt-injection scanning is now part of the loop's prompt path: `src/molt/injection_scan.py` (`scan_text`
  with bilingual instruction-pattern rules and percent/HTML decode re-checks) is called per world item from
  `planner.build_user_prompt`, which records the suspicious count in `LAST_PROMPT_BUDGET['injection_suspicious']`.
  Artisan's LLM output budget is raised to 8000 tokens (with a concise test-file hint) and the Steward reviewer
  prompt now tells the model to avoid volatile timing lines in evidence quotes.
- Injection hit logging (loop-delivered): `planner.build_user_prompt` records suspicious items in
  `LAST_PROMPT_BUDGET['injection_items']`, `generate_requirements` writes one `injection_suspicious` audit event
  (entity `planner:items`, details `count`/`items`) when any hit occurs, and `scout.run_cycle` records
  `injection_suspicious` in `cycle_done`. `GET /api/v1/sources` now returns `injection_scan_enabled: true` plus
  the latest 10 `injection_events` (count / items / patterns) and the `/sources` page renders them as a table.
- Kernel guards W-02/W-03/W-07 are wired end to end: the Steward runs `verifier_guard.flag_verification_bypass`
  before the LLM review (verification-bypassing diffs are rejected outright), re-runs a sampled test file from the
  worktree via `world.accept_verdict` before merging, and compares candidate test results with the cached
  active-version baseline from the new `src/molt/regression.py` (`run_suite` / `regression_guard`). The Anchor
  caches one baseline per version under `state/baselines/` and rolls back a deployment whose candidate regresses
  any baseline-passed test (`deploy_regression_failed`).
- New `tests/contract/` layer (16 offline contract tests): a queue-driven `FakeLLMClient` and temp git repos drive
  `scout.run_cycle`, `artisan.process_task`, `steward.review_task` and `anchor.handle_pending` end to end without
  network or real LLM calls. Baseline coverage is recorded (tests + tests/auto combined: 80% of `src/molt`).
- Evaluation engineering (E2-2 / B-04): `failure_taxonomy` maps task rejections, model failures and deployment
  failures to six deterministic classes (tests_failed, model_truncated, rules_rejected, review_rejected,
  budget_exhausted, deploy_failed) and the Steward/Artisan/Anchor record `failure_class` on tasks and audits.
  `scripts/eval_replay.py` replays the frozen 9-card baseline set (`docs/evals/replay_set.json`) offline, writes
  `docs/evals/replay-report.md` + `baseline.json` (failure_class distribution, CV gate at 0.15, shortcut scan)
  and logs an `eval_replay` audit event; first baseline: solve_rate 1.000 across 3 repeats, CV 0.000,
  distribution model_truncated=9 / review_rejected=5 / rules_rejected=2, 0 shortcut flags.
- Release discipline (E3-1): `scripts/verify_release.sh` gates a release on the full CI suite, Ledger audit
  chain, red-line guard, `molt doctor` readiness, active snapshot + baseline cache and product-version/CHANGELOG
  consistency; `scripts/rollback_drill.sh` runs an isolated four-step Anchor rollback drill (healthy switch,
  regression rollback, missing snapshot, manual rollback) and records the result in
  `docs/runbooks/rollback-drill.md`. The release procedure lives in `docs/runbooks/release.md`; the product
  version stays `0.1.0` until the 1.0.0 gate.
- Knowledge trust tiers (B-03, schema v3): `knowledge` gains `trust / source / sha256 / expires_at`; existing rows
  are migrated to `trust=legacy` and leave prompts, while `Ledger.add_knowledge` is now a whitelisted write gate
  (allowed sources, trust validation, URL/credential/length cleaning, ISO expiry, sha256). Prompts (Artisan,
  Planner history and the self snapshot) only read `operator` / `internal_verified` unexpired entries via
  `recent_prompt_knowledge`. `GET /api/v1/knowledge` exposes the new fields and `/knowledge` renders trust badges,
  expiry, source and hash. Operator docs live in `docs/adr/` (4 ADRs) and `docs/runbooks/` (startup, shutdown,
  deploy, rollback, troubleshooting).

### Changed
- Verdict evidence comparison now normalizes line endings (CRLF/CR to LF), tolerates re-wrapped whitespace and
  stripped diff `+`/`-` markers, and resolves short artifact aliases (`tests`/`diff`); reviewer evidence items are
  stored in the `task_rejected` audit details so false positives can be diagnosed.
- Prompt redaction now also masks hidden-audit case identifiers (`AUDIT-CASE-*`), not only the full case text.
- Code hygiene: lint and type-check baseline cleared to zero; Steward pause state moved to module scope;
  no behavioural change intended.

### Removed
- MVP-era file-based seen import (`state/seen.json`) and stale runtime leftovers (old launcher batch files,
  a stale task worktree, merged `auto/task-*` branches).

## [0.1.0] - 2026-12-24

### Added
- Self-evolution MVP loop: Scout → Ledger → Steward → Artisan → Anchor, running roles from immutable version
  snapshots with automatic deploy and rollback.
- Shared Ledger (`state/ledger.sqlite`, WAL) with hash-chained audit events, requirement cards, task leases,
  artifacts, knowledge entries, seeds, feature nodes and meta state.
- World ingest from arXiv and GitHub with `seen` de-duplication, cursor windows, request spacing and 429
  cooldown; LLM requirement drafting with size/source/path/dedup gates.
- Idle handling: backoff for empty cycles and a full idle halt with periodic wake-up probe.
- Read-only dashboard (`/api/state`, `/health`) and hidden-audit deploy gate.
