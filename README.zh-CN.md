# Molt — 自进化 AI 智能体框架（RSI）

[English](README.md) | 简体中文

**Molt** 是一个开源的**自进化 AI 智能体框架**，聚焦**递归自我改进（RSI）**。从种子与共享知识库出发，自主 LLM 智能体调研 arXiv/GitHub、规划需求、编写并测试代码、评审变更、部署经过验证的版本，并在失败时自动回滚；人类通过明确的验证闸门保持控制。同一闭环既可以让 Molt 自身持续进化，也可以从种子**孵化全新的智能体项目（Nova）**。

中文关键词：自进化智能体 · 递归自我改进(RSI) · 自主编程智能体 · LLM 编排 · 多智能体系统 · Agentic AI · 智能体孵化 · 自主验证与回滚

当前版本：**1.6.1**。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md) 与 [docs/MILESTONES.md](docs/MILESTONES.md)。

![Molt Web 控制台 — 自进化需求队列](docs/assets/molt-console-requirements.png)

## 安装

一键安装（Linux / macOS / Windows Git Bash）：

```bash
./install.sh          # 创建 .venv、安装 Molt 与 dashboard 依赖、复制 .env.example -> .env
./install.sh --dev    # 同时安装开发工具（ruff、mypy）
./install.sh --web    # 同时构建 Next.js 控制台到 web/out（需要 Node.js >= 20.9）
```

可用环境变量覆盖：`MOLT_PYTHON`（Python 解释器）、`MOLT_VENV`（虚拟环境路径）、`MOLT_PIP_INDEX_URL`（pip 源，默认清华 PyPI 镜像）。也可以按下方「快速开始」手动安装。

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

## 特性

- **自进化闭环**：Scout → Steward → Artisan → Anchor，由 LLM 规划、自主编码、测试执行与评审驱动。
- **验证优先的自我修改**：冻结内核、沙箱候选改动、红线检查、隐藏审计闸门、部署快照与自动回滚。
- **递归自我改进（RSI）**：每次合并都生成版本化快照，下一轮在此基础上继续进化。
- **项目孵化（Nova）**：从种子创建新项目，复用同一闭环生长、评审、部署直至毕业。
- **可审计设计**：哈希链 SQLite Ledger 记录需求、任务、产物、知识、事件与心跳。
- **双语 Web 控制台**：Next.js + FastAPI 看板，zh-CN/en 国际化，支持角色控制、版本回滚与热设置。
- **轻量核心**：核心仅依赖 Python 标准库，看板额外使用 FastAPI 与 Next.js。

## 适用场景

- 自主编程智能体（Autonomous Coding Agent）与 LLM 智能体框架实验
- 递归自我改进（RSI）研究与安全的自我修改系统
- 多智能体编排、评估与验证测试台
- 从人类种子快速孵化小型软件项目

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

## 常见问题

### 什么是自进化智能体？
自进化智能体是一类由 LLM 驱动的系统，能在闭环中改进自己的代码或行为：发现或接收目标、规划任务、编写并测试代码、评审结果、部署上线并从失败中学习，同时受到人类设定的安全与验证闸门约束。

### 什么是递归自我改进（RSI）？
递归自我改进（RSI）是指系统的改进成果由系统自身产生，并成为下一轮改进的基础。Molt 通过版本化快照、验证闸门、回归基线和回滚机制实现 RSI，让每次迭代都可审计、可回退。

### Molt 与 AutoGPT、CrewAI、OpenHands 有何不同？
Molt 不是通用聊天智能体搭建器，而是闭环的**自进化编程与孵化框架**，专注于安全地修改自身代码仓库并交付经过验证的版本：冻结内核边界、沙箱 worktree、隐藏审计闸门、回归守卫、部署快照、回滚与哈希链账本都内建于闭环中。

### Molt 能从种子孵化新项目吗？
可以。Nova 孵化模式会用目标初始化一个全新工作区，在同一工作区运行 Scout/Steward/Artisan 闭环，并在验收测试通过后让项目毕业。

### Molt 使用什么技术栈？
Python 3.11+（核心仅标准库）、FastAPI、SQLite（WAL）、Next.js/React/TypeScript 前端，以及任意兼容 OpenAI JSON 接口的 LLM 服务。

### Molt 是开源项目吗？
是的，Molt 采用 MIT 许可证开源。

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

