# ADR 0001：控制台采用 Next.js 静态导出，由 FastAPI 托管（1.1.0 起支持登录鉴权与受控写操作）

- 状态：已采纳（F0/F1/F2）
- 关联：`web/`、`src/molt/dashboard.py`、`src/molt/api.py`、`src/molt/summary.py`

## 背景

看板需要可观测、可交付，同时生产环境（Windows 开发机/单机部署）不应长期运行 Node 进程。旧内联 HTML 看板（`/api/state` 2s 全量轮询 ~42KB/s）缺少路由、国际化与可测试性。

## 决策

1. 控制台使用 Next.js 15（App Router、React 19、TS strict、Tailwind v4），`output: "export"` 静态导出到 `web/out`，由 FastAPI 的 `dashboard.py` 直接托管；生产不启动 Node。
2. 读数据面全部走 `/api/v1/*` 只读 JSON（`src/molt/api.py` 构造载荷；`summary.py` 提供 ETag/304）；旧 `/api/state` 与 `MOLT_UI=legacy` 已在 F2-3 删除，`/api/*` 未知路径统一 JSON 404。
3. 静态导出无运行时动态路由：列表详情用查询参数（`?req=`/`?task=`）+ 自写 `useUrlParams`（history.replaceState + popstate），不使用 `useSearchParams`。
4. SPA 深链回退按 `full_path` → `full_path.html` → `full_path/index.html` 依次尝试，并做 `resolve()`+`parents` 路径穿越校验，避免 `/requirements` 落到 index 或越权读文件。
5. 读数据面只读；1.1.0 起受控写操作（种子编辑、管家对话、启停自进化、版本回滚、用户/菜单管理）必须登录鉴权并写入审计记录；枚举英文值在后端，中文标签映射只在前端 i18n；i18n 字典 zh-CN 默认 + en，由 `scripts/check_i18n.py` 在 CI 强制对齐。
6. 质量门：MSW+vitest 组件测试、Playwright e2e（含 axe 浅/深零 serious）、ESLint、bundle 预算（首屏 gzip ≤180KB）。fixtures 由 `scripts/export_web_fixtures.py` 脱敏导出，测试不依赖真实账本状态（ops 等易变数据用 MSW/page.route 覆盖）。

## 后果

- 部署只需 Python 进程（`.venv` dashboard）+ 静态文件；`/api/ready` 作为就绪探针。
- 旧看板已下线（F2-3）：内联 HTML、`MOLT_UI=legacy` 与 `/api/state` 已删除；看板只托管静态导出（缺失时 503 `console_not_built`），所有数据来自 `/api/v1/*`。
- 浏览器验收与截图需用户本机会话（Hermes 终端在 Session 0，GUI 不可见）。
