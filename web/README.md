# Molt web console (Next.js)

Static-exported Next.js console served by the Molt dashboard (`python -m molt dashboard`).
Read data comes from `/api/v1/*` (polling `GET /api/v1/summary` every 2 seconds); write actions
(seed editing, Steward chat, loop start/stop, version rollback, user/menu management) require a
signed-in session and are recorded in the audit trail.

## Requirements

- Node >= 20.9 (see `.nvmrc`, pinned to 24)
- npm registry is pinned to the domestic mirror in `.npmrc` (`https://registry.npmmirror.com`)

## Commands

```bash
cd web
npm ci                  # install from the committed lockfile
npm run dev             # dev server on http://127.0.0.1:3000
npm run typecheck       # tsc --noEmit
npm run lint            # eslint (flat config: next core-web-vitals + typescript)
npm run test            # vitest (Testing Library + MSW against redacted fixtures)
npm run e2e             # playwright (system Chrome; starts e2e/stub-server.mjs)
npm run build           # static export to web/out (served by the dashboard)
```

From the repo root:

```bash
python scripts/export_web_fixtures.py   # refresh redacted fixtures from the ledger
python scripts/check_bundle.py          # first-load JS gzip budget (180 KB)
python scripts/tasks.py web-ci          # lint + vitest + typecheck + build + bundle + e2e
```

Development against a local backend (CORS is only enabled on the backend when `MOLT_DEV_CORS=1`):

```bash
# terminal 1 (repo root, project venv)
MOLT_DEV_CORS=1 PYTHONPATH=src .venv/Scripts/python -m molt dashboard --port 8899
# terminal 2
cd web && NEXT_PUBLIC_API_BASE=http://127.0.0.1:8899 npm run dev
```

Production: build (`web/out`), then start the dashboard — with `MOLT_UI=next` (default) it serves the export
at `/` with SPA fallback; `MOLT_UI=legacy` falls back to the old inline HTML page.

## Routes

| Path | Content |
|---|---|
| `/` | overview: versions, roles, counts, recent events |
| `/roles` | per-role heartbeat / activity detail |
| `/requirements` | requirements list (filters + paging) and detail panel via `?req=<REQ_ID>` |
| `/tasks` | task list and detail panel via `?task=<id>` with artifact viewer |
| `/events` | event stream with cursor paging (`before_id` / `after_id`), filters, JSON detail |
| `/features` | feature tree |
| `/seed` | seed goal / criteria / red lines / versions |
| `/versions` | version snapshots with active/previous/pending flags |
| `/knowledge` | knowledge entries (kind filter + paging) |
| `/sources` | world sources, cursors, recent scout cycles (injection section pending B-01) |
| `/ops` | readiness checks (same set as `molt doctor` / `/api/ready`) |

Detail views use query parameters instead of dynamic path segments because `output: "export"` cannot
pre-render runtime ids; filters, paging and selection live in the URL (shareable, reload-safe). The console
talks only to `/api/v1/*` (summary polled every 2s while visible + on-demand page endpoints) and never to the
legacy `/api/state`.

## Layout

```
src/app/          App Router routes (layout, page per route, globals.css)
src/components/   AppShell (nav/badges/banners/footer), page views, ui.tsx helpers, toggles
src/i18n/         zh-CN.json (default) + en.json dictionaries and the I18nProvider / t() helper
src/lib/          API client, types, formatting, polling (useSummary), useApi, useUrlParams, SummaryContext
src/test/         MSW handlers/server, render helper, redacted fixtures (exported by the python script)
e2e/              stub-server.mjs (static out + fixture API) and Playwright specs (incl. axe scan)
```

## Tests

- `npm run test` — vitest + Testing Library + MSW; fixtures are redacted snapshots (free text replaced with
  `[redacted]`, no URLs/e-mails/paths) regenerated with `python scripts/export_web_fixtures.py`.
- `npm run e2e` — Playwright on system Chrome (`channel: "chrome"`), served by `e2e/stub-server.mjs` (no real
  ledger needed); six scenarios cover overview/language/theme, requirements filter+detail, task deep link +
  artifact, events cursor stream, ops readiness, and an axe accessibility scan in light and dark themes.
- `python scripts/check_bundle.py` enforces the first-load JS gzip budget (180 KB) on `web/out/index.html`.

## i18n rules

- Default language is **zh-CN**; `en` is the second language. Selection is stored in `localStorage`.
- Every visible string goes through `t("key")` from `useI18n()` — no hardcoded copy in components.
- Keys are dotted (`overview.version.active`). `python scripts/check_i18n.py` (part of
  `python scripts/tasks.py ci`) fails when the two dictionaries drift or a literal `t("...")` key is missing.
- Backend enum values (`status`, `phase`, actors) stay in English; labels come from the dictionaries.
