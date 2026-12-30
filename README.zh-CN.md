# Molt

[English](README.md) | 简体中文

Molt造物者是以种子为起点、共享知识库协同，AI自动调研开发、人工核验，可自我迭代或孵化新系统，实现复制变异的自演化(RSI)框架。

当前版本：**1.6.1**。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md) 与 [docs/MILESTONES.md](docs/MILESTONES.md)。

## 角色

| 角色 | 进程 | 职责 |
|---|---|---|
| **Scout** | `python -m molt scout` | 只读轮询 arXiv / GitHub，用 `seen` 去重，让 LLM 生成需求卡，做前置过滤（规模闸门、来源校验、去重）；世界长期无新条目时请求空转停止。 |
| **Steward** | `python -m molt steward` | 选取 proposed 需求，超限拆分，建任务，验收交付物（复跑测试 + LLM 判定），合并通过的分支、打 tag 并请求部署。 |
| **Artisan** | `python -m molt artisan` | 领取任务（租约），在 git worktree 中由 LLM 修改白名单源码并新增 `tests/auto/` 测试，跑测试、提交分支。 |
| **Anchor** | `python -m molt anchor` | 固定监督者：用不可变版本快照拉起三个角色、监督心跳、按 `pending_version` 切换版本、新版本不健康时回滚，处理空转停止与探测唤醒。 |
| **看板** | `python -m molt dashboard --port 8899` | 控制台（静态 Next.js 导出 + `/api/v1/*`、`/api/ready`、`/health`），FastAPI 提供；登录后支持种子在线编辑、管家对话、启停自进化、回滚与用户/菜单管理。 |

**Ledger**（`state/ledger.sqlite`，WAL）保存需求、任务（含租约）、产物、经验、哈希链 `events` 审计、
seen、种子、功能节点以及 meta（active/previous/pending 版本、心跳、角色实时活动、空转状态）。

## 快速开始

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple \
    -e ".[dashboard,dev]"          # Linux/macOS 用 .venv/bin/python
cp .env.example .env               # 填 MOLT_LLM_API_KEY（配置 GITHUB_TOKEN 可提高限额）

# 监督闭环（四角色）
PYTHONPATH=src python -m molt anchor

# 单次命令
PYTHONPATH=src python -m molt scout --once --json
PYTHONPATH=src .venv/Scripts/python -m molt dashboard --port 8899
```

说明：
- 除看板外核心只用标准库，任意 Python >= 3.11 可跑角色；看板依赖 `dashboard` extra（fastapi + uvicorn），请用项目 `.venv`。
- 版本切换由 Anchor 驱动；开发者热修走 `sandbox.snapshot_src()` + `pending_version` / `pending_previous` meta（见 `docs/`）。

## 开发任务

`scripts/tasks.py` 是统一入口（仅标准库）：

```bash
python scripts/tasks.py list
python scripts/tasks.py ci          # compile + tests + tests/auto + ruff + i18n + web-bundle + mypy + audit + redline
python scripts/tasks.py test
python scripts/tasks.py test-auto
python scripts/tasks.py lint
python scripts/tasks.py i18n        # 前端 i18n 字典：双语 key 对齐 + 字面 key 覆盖
python scripts/tasks.py typecheck
python scripts/tasks.py audit       # 校验账本哈希链
python scripts/tasks.py redline     # 冻结内核 / 预算 / 白名单 / deploy-gate 红线
python scripts/tasks.py web-build   # 可选：npm ci（npmmirror）+ typecheck + next build → web/out
python scripts/tasks.py web-lint    # 可选：ESLint（flat 配置）
python scripts/tasks.py web-test    # 可选：vitest + Testing Library + MSW
python scripts/tasks.py web-e2e     # 可选：Playwright e2e（系统 Chrome；本地桩服务 + fixtures）
python scripts/tasks.py web-ci      # 可选：web-lint + web-test + typecheck + build + bundle + e2e
```

## 目录

```
src/molt/            内核与角色（config、llm、ledger、world、planner、scout、steward、artisan、anchor、
                     sandbox、dashboard、features、seed、sizing、hidden_audit、heldout、ab_eval、budget、
                     recovery_store、revision_proposer、verdict_evidence、verifier_guard、memory_gate 等）
tests/               主测试（45）          tests/auto/   候选生成测试（115）
scripts/             tasks.py（任务入口）、redline_check.py（红线守卫）
seed/                人类种子（SEED.md）
features/            功能树（F-001..F-010 + TREE.md）
requirements/        需求卡（REQ-*.md）
docs/                中文设计文档：架构图、借鉴 ARTEX 方案、工程化设计、开发规范、MILESTONES
state/               运行时（Git 忽略）：ledger.sqlite、versions/<tag>/src、artifacts、logs、worktrees
web/                 Next.js 控制台（默认中文，可选英文）；静态导出在 web/out，由看板后端托管
```

## 测试

```bash
PYTHONPATH=src python -m unittest discover -s tests          # 主测试 45 项
PYTHONPATH=src python -m unittest discover -s tests/auto     # 候选生成测试 115 项
```

## 红线

- `src/molt/{ledger,steward,artisan,anchor,config,llm,sandbox}.py` 为**冻结内核**：候选补丁不可修改。
- 候选只可修改 `scout.py`、`planner.py`、`world.py`、`__main__.py`、新建 `src/molt/*.py` 与 `tests/auto/test_*.py`。
- 预算：单候选 ≤ 3 文件、≤ 200 行变更；禁止字面量（subprocess / socket / eval / shutil / api_key / ...）。
- 隐藏审计部署闸门拒绝削弱断言与跳过测试；`scripts/redline_check.py` 在 CI 中复核红线。

## Web 控制台

控制台在 `web/`（Next.js App Router，静态导出）。`npm run build` 生成 `web/out`，看板在 `/` 托管（含 SPA 回退、未知 `/api/*` 返回 JSON 404；导出缺失时返回 503 `console_not_built`）。旧内联 HTML 页、`MOLT_UI=legacy` 与 `/api/state` 已在 F2-3 删除；读数据来自 `/api/v1/*`。

控制台登录（1.1.0）：初始管理员账号 `admin`，默认密码 `admin123`（可用 `MOLT_ADMIN_PASSWORD` 覆盖；登录后请在右上角账号菜单修改密码）。登录后可在线编辑种子（管家 Steward 判断并创建/更新需求卡、按需派发任务）、与管家对话、启动/停止自进化、回滚版本（管理员还可管理用户与菜单，并在「系统设置」调整 Scout 轮询间隔、空闲停止阈值与功能开关，配置存账本、热生效）；所有写操作均记入审计。开发命令见 [web/README.md](web/README.md)（npm 源已在 `web/.npmrc` 固定为 npmmirror）。
质量门：ESLint、vitest + MSW（跑脱敏 fixtures，用 `python scripts/export_web_fixtures.py` 重新导出）、Playwright e2e含 axe
（浅色 + 深色）与首屏 JS gzip 预算（`scripts/check_bundle.py`，180KB）。

## 约定与发版

- 代码、注释、日志与 git commit 用**英文**；`docs/` 设计/过程文档与需求卡用**中文**；README 与 CHANGELOG 采用**中英双语（默认英文）**。
- 发版从严：版本号遵循 SemVer，只有完整 `ci` 通过后才允许更新 CHANGELOG（双语）与 `docs/MILESTONES.md` 并改版本号/打产品 tag；部署 tag（`v-REQ-*-tN`）不是产品发版。
- 所有外部组件下载一律国内源（PyPI 清华源、npmmirror、hf-mirror、gh-proxy）。
- 完整规则见 [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)。

## 许可证

[MIT](LICENSE) © 2026 Gerryqi

