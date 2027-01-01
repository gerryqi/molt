# Molt Development Guidelines

- Version: v1 (2026-12-24)
- Scope: all development activity in the Molt repository (kernel changes / requirement-card edits / frontend / docs / releases)
- Basis: the six development requirements issued by the user on 2026-12-24, recorded here; where they conflict with the existing `docs/工程化设计方案.md` or `docs/借鉴ARTEX-功能需求方案.md`, the stricter rule applies

---

## 1. Language Conventions (what language to write in)

| Artifact | Language | Notes |
|---|---|---|
| Source code, docstrings, comments, log text (inside code) | **English** | Includes variables/functions/file names, error messages, and output of tools under `scripts/` |
| git commit message / branch names / product tags / PR descriptions | **English** | Conventional Commits: `feat(scope): ...` / `fix` / `docs` / `chore` / `refactor` / `test` |
| `requirements/*.md` cards, `features/*.md` feature tree, `seed/SEED.md` | **Chinese** | Card fields (title/acceptance/change_points) are written in Chinese; code identifiers (function names, paths, status enums) stay in English as-is |
| All design and process documents under `docs/` (proposals, ledgers, guidelines, ADRs, runbooks) | **Chinese** | Including `MILESTONES.md` (this file is maintained in English) |
| Frontend UI copy | **i18n dictionaries** (zh-CN default, en optional) | No hardcoded Chinese/English copy in components; always use `t(key)` |
| `README` / `CHANGELOG` | **English default + Chinese mirror** | `README.md` / `README.zh-CN.md`, `CHANGELOG.md` / `CHANGELOG.zh-CN.md`, updated in sync; READMEs link to each other |

Cheat sheet: **use English for anything a machine or the code repository reads; use Chinese for human-oriented design and process documents**.

## 2. Frontend Internationalization (Next.js console)

- Default language is **zh-CN**; **en** is also available; the language selection is stored in localStorage/cookie, falling back to zh-CN when unset.
- All copy (navigation, headings, status badges, buttons, empty/error states, aria-labels, page `<title>`) goes into the dictionary files `web/src/i18n/{zh-CN,en}.ts`.
- Components may only call `t("key")`; keys are dot-separated (`requirements.status.proposed`), and Chinese source text must never be used as a key.
- Missing keys: error in development (console.error + red box); in production fall back to zh-CN copy and emit a metric. CI verifies that the key sets of zh-CN and en are identical.
- Dates/times/numbers use `Intl.DateTimeFormat` / `Intl.NumberFormat` (in the current language); times show local timezone plus a UTC tooltip; status enum mappings also use dictionaries (the backend returns English enum values only).
- Backend error codes are mapped to dictionary copy rather than rendering raw English backend errors.

## 3. Requirements and Process Documents

- Requirement cards, proposals, retrospectives, ledgers, and review records are always written in Chinese.
- Code entry points referenced in requirement cards use backticks with exact English names (e.g. `src/molt/planner.py::generate_requirements`); never use Chinese as a function name or path.
- Every development batch must update `docs/MILESTONES.md` (status/completion/evidence/pitfalls/next steps/change log) in the same commit as the code.

## 4. CHANGELOG and README

- CHANGELOG follows Keep a Changelog + SemVer; `[Unreleased]` is always kept at the top.
- Entry style: describe how capabilities/behaviour changed; do not list files, function names, test counts, or commit hashes (those belong in `MILESTONES.md`).
- Both versions stay in sync: `CHANGELOG.md` (English, default) and `CHANGELOG.zh-CN.md` (Chinese) entries correspond one-to-one; their headers link to each other.
- README is likewise bilingual and cross-linked; the English version is the default entry point (used for GitHub/package descriptions).
- Write new features/behaviour changes into `[Unreleased]` during the development batch itself; do not catch up at release time.

## 5. Versioning and Release Discipline (no casual releases)

- Two version lines, never confuse them:
  1. **Product version (SemVer)**: recorded in `pyproject.toml` `version`, README "Current version", CHANGELOG heading, and git tag `vX.Y.Z`.
  2. **Deployment tag**: `v-REQ-*-tN`, generated automatically by Steward on every merge (version snapshot directory name). It is **not** a product release and does not trigger CHANGELOG or version-number changes.
- Version-number rules: breaking change/cleanup → MAJOR; new capability → MINOR; bug fix only → PATCH. Never bump without a reason.
- **Release process (only when all steps pass may the version be bumped and tagged)**:
  1. `bash scripts/verify_release.sh --version X.Y.Z` passes completely (includes `scripts/tasks.py ci` 10/10: compile / test / test-auto / lint / i18n / web-bundle / typecheck / audit / redline / secret-hygiene, plus audit_ok / redline / secrets / milestones / doctor / snapshot / version) and `bash scripts/rollback_drill.sh --record docs/runbooks/rollback-drill.md` passes 4/4 (see `docs/runbooks/release.md`)
  2. Both CHANGELOGs move the `[Unreleased]` content to `[X.Y.Z] - YYYY-MM-DD` and open a fresh empty `[Unreleased]`
  3. `docs/MILESTONES.md` is updated with the corresponding phase status and evidence
  4. The `pyproject.toml` version and the README current version are updated in sync
  5. Tag `vX.Y.Z` and push; leave evidence of deployment verification (real machine/closed loop)
- Current status: **formal release `1.4.0` published (2026-12-29, git tag `v1.4.0`: introspective requirement cards, creator-mode minimal loop F-008, idle-halt deployment race fix)**; previous releases: `1.3.0` (2026-12-29, LLM round tracing and role console), `1.2.0` (2026-12-24, tag `v1.2.0`), `1.1.0`, `1.0.0`; the engineering phase stayed at `0.1.0`. Any future version bump must continue to follow the full SemVer process in §5; no unmotivated bumps or arbitrary tags.

## 6. External Component Downloads Always Use Domestic Mirrors

| Ecosystem | Mirror |
|---|---|
| pip / uv | `https://pypi.tuna.tsinghua.edu.cn/simple` |
| npm / pnpm | `https://registry.npmmirror.com` (written into `.npmrc` when the frontend repo was created: `registry=https://registry.npmmirror.com`) |
| HuggingFace models/datasets | `https://hf-mirror.com` (`HF_ENDPOINT`) |
| GitHub raw downloads (templates/archives) | prefix `https://gh-proxy.com/` |
| Node package tooling | corepack is unavailable on this machine; use system npm; `npm i -g` uses the same registry |

- Installation commands are written into scripts/README/CI and kept consistent in all three places; do not rely on direct overseas connections.
- Do not re-download installed tools; before adding a new dependency, check whether an equivalent standard-library implementation already exists.

## 7. Commits and Quality Gates

- Commit granularity follows functional modules; use `git add <explicit paths>`, never `git add -A` to pick up unrelated files.
- Commit messages are in English; one commit does one thing (docs and code are committed separately; MILESTONES goes in the same commit as its batch).
- Every batch must finish with `python scripts/tasks.py ci` fully green (compile / test / test-auto / lint / typecheck / audit / redline).
- Red lines (see `scripts/redline_check.py`): frozen-kernel files `ledger/steward/artisan/anchor/config/llm/sandbox` plus the gate modules `proof_gate/reviewers/repeat_failures` must not be modified by candidates; candidates may only modify `scout/planner/world/__main__.py`, add new `src/molt/*.py`, and add `tests/auto/test_*.py`; each card has ≤2 acceptance criteria / ≤2 change points / ≤150 lines; sandbox ≤5 files / ≤260 lines; hidden audit tokens must not appear in prompts; `.env` must never be committed. Modifying the frozen kernel is developer-track work and requires unit tests + redline check to pass.
- Console (web/) evolution (F-023, ADR 0008): candidates may edit `web/src/{components,lib,app,i18n}` and create
  `web/src/components/[A-Z]*.tsx` / `*.test.tsx`, `web/src/lib/[a-z_]*.ts`, `web/src/app/[a-z0-9/**]*.tsx`;
  `web/package.json`, build/test configs, `web/src/i18n/index.tsx`, `LoginView.tsx`, `AuthContext.tsx`, `web/e2e/`,
  `web/src/test/`, `web/src/app/{login,users,menus}/` and existing `*.test.tsx` stay frozen/read-only; budget is
  5 files / 260 lines; a web diff must pass `web_gate` (static i18n/CJK/test-shape + node gate when toolchain present).
- New modules must include "caller assertions" (unit tests + a real entry-point call), otherwise they count as undelivered (historical lesson: 7 orphan functions).

## 8. Cleanup and Hygiene

- Deprecated features, compatibility branches, and leftover files (such as the MVP's `state/seen.json`, old startup bats, expired worktrees/branches, local caches) must be **deleted promptly**; do not leave them in the repository or under `state/`. `state/` keeps only: `ledger.sqlite`, `logs/`, `artifacts/`, `versions/`, `worktrees/`, `world_cursors.json` (plus subsequent backup directories).
- Local caches (`__pycache__`, `.mypy_cache`, `.ruff_cache`, `node_modules`, `.next`, `out`) are not committed and are cleaned up at the end of each batch.
- End-of-batch check: `git status --short` should contain only the expected changes for that batch.

## 9. Pre-commit Checklist

- [ ] Code comments/logs/commits are all English; README/CHANGELOG are updated in both languages
- [ ] `python scripts/tasks.py ci` 10/10 PASS (run `bash scripts/verify_release.sh --version X.Y.Z` again at release time)
- [ ] `docs/MILESTONES.md` status/evidence/change log updated (same commit)
- [ ] `CHANGELOG.md` + `CHANGELOG.zh-CN.md` `[Unreleased]` entries describe this batch's behaviour changes
- [ ] Frozen kernel untouched (or developer-track work with unit tests)
- [ ] New/deleted files verified; no leftover junk; no secrets committed (`.env` remains ignored)
- [ ] No unmotivated version bump / no product tag (follow the full §5 process at release time)

## 10. Public Repository Flow (molt-dev → molt)

- All development is committed and pushed to the private repository `gerryqi/molt-dev` first (`feat/self-evolution`). The public repository `gerryqi/molt` only receives sanitized snapshots on `main` and must never contain private git history, private tags, `state/`, or secrets.
- The two repositories have unrelated histories (the public repo starts from an `init` snapshot), so a direct cross-repository PR from `molt-dev` is not possible. Publish changes through a snapshot PR in `gerryqi/molt`:
  1. Push the completed work to `molt-dev` and note the commit SHA.
  2. Clone `gerryqi/molt`, create a branch `sync/<short-sha>` from `main`, and replace the tracked tree with the matching snapshot from `molt-dev` (including executable bits such as `install.sh` and `scripts/watchdog.sh`). Never add ignored/untracked files.
  3. Commit with an English Conventional Commit message, push the branch, and open a PR to `main`:
     `gh pr create --repo gerryqi/molt --base main --head sync/<short-sha> --title "<English title>" --body "<English summary + molt-dev SHA>"`
  4. Merge the PR (`gh pr merge --squash --delete-branch`) and verify the public `main` tree matches the private snapshot.
