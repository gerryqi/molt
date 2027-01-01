# ADR 0008：控制台（web/）可演化——白名单、冻结边界与预算

- 状态：已采纳（2027-01-01，F-023）
- 背景：此前自演化循环只能改 `src/molt/{scout,planner,world,__main__}.py`、新增 `src/molt/*.py` 与 `tests/auto/test_*.py`，`web/**` 一律 `path is not editable` —— 控制台的 UI 需求卡只能被改写成后端等价物或直接阻塞。本批把 `web/` 改成"可演化但有边界"。
- 相关：`src/molt/workspace.py::SELF_*`、`src/molt/sandbox.py::_check_path`、`src/molt/web_gate.py`、`scripts/redline_check.py`、`docs/runbooks/web-evolution.md`

## 决策

1. **可写（existing files，`editable_prefixes`）**：`web/src/components/`、`web/src/lib/`、`web/src/app/`、`web/src/i18n/`（i18n 仅 `zh-CN.json` / `en.json`，`index.tsx` 冻结）。
2. **可新建（`new_file_patterns`）**：`web/src/components/[A-Z]*.tsx`、`web/src/components/[A-Z]*.test.tsx`、`web/src/lib/[a-z_]*.ts`、`web/src/app/[a-z0-9/**]*.tsx`。
3. **永久冻结（精确名单 `SELF_FROZEN`）**：`web/package.json`、`web/package-lock.json`、`web/next.config.mjs`、`web/next-env.d.ts`、`web/tsconfig.json`、`web/postcss.config.mjs`、`web/eslint.config.mjs`、`web/vitest.config.ts`、`web/vitest.setup.ts`、`web/playwright.config.ts`、`web/src/i18n/index.tsx`、`web/src/components/LoginView.tsx`、`web/src/lib/AuthContext.tsx`（"未经人工确认不得改登录逻辑"落成代码级边界；改这些必须人工改）。
4. **冻结前缀（`protected_prefixes` 追加）**：`web/e2e/`、`web/src/test/`、`web/src/app/login/`、`web/src/app/users/`、`web/src/app/menus/`。
5. **既有测试只读（`readonly_patterns`）**：`\.test\.[jt]sx?$`、`\.spec\.[jt]sx?$` —— 现有 `*.test.tsx/ts` 不可编辑；新增测试文件走 new-file pattern。
6. **预算放宽**：`sandbox.MAX_FILES 3→5`、`sandbox.MAX_LINES 200→260`；`scripts/redline_check.py::_check_budgets` 的上限同步改 5/260（redline 仍把自己钉死在这两个数上，循环改不到）。理由：一个最小 UI 改动 = 组件 + 新测试 + zh-CN.json + en.json = 4 文件；不改预算则 web 卡永远过不了 `apply_candidate`。`sizing` 卡片预算（≤2 改动点 / ≤2 验收 / ≤150 行）**不变**。
7. **验收分层（`web_gate.py`，只在 diff 触及 `web/` 时运行）**：
   - 静态门（永远，纯 stdlib）：i18n 两字典键对齐 + 组件里每个 `t("key")` 都在字典里 + 新增的 `.ts/.tsx` 行里不得出现 CJK 字面量（文案必须进字典）+ 新增 web 测试必须有 `import` 和 `expect(`。
   - node 门（仅当 `npm` 可用且 `web/node_modules` 存在）：`npm run lint` → `npm run typecheck` → `npx vitest run` →（`web.build_gate` 开）`npm run build` → `scripts/check_bundle.py`（首屏 180 KB 预算）；新增 web 测试另做 base-fail 证明（merge-base 上必须失败）。
   - 无工具链时 node 门记 `skipped` 且**不阻塞**（`web.node_gate` / `web.build_gate` 可关）；静态门仍生效。
8. **合并后发布产物**：合并成功且 node 门构建出 `out` 时，steward 把工作树里的 `web/out` 复制到 `repo/web/out`（dashboard 托管的就是它），审计 `web_out_published`。
9. **`web_gate.py` 一并冻结**（`SELF_FROZEN` ↔ `redline_check.EXPECTED_FROZEN` 双处一致）。

## 被否决的替代方案

- 只放开 `web/src/components` 不放 i18n → UI 文案进不了字典，`check_i18n` 必红，卡做不成。
- 允许改 `web/package.json` → 等于允许循环给自己加依赖（供应链面），不做。
- 让每条 web 任务都跑 Playwright e2e → 需要 `npm run build` + Chrome，分钟级；留在 `python scripts/tasks.py web-ci` 的人工/发布门（若以后进循环，建议抽样）。

## 后果

- 循环能自己改控制台的组件/页面/字典，但改不到构建配置、登录/用户/菜单页面与既有测试；门禁证据（`web_gate` 审计）可追溯。
- 没有 `web/node_modules` 的机器上，web 改动只能过静态门，且 `web/out` 不会更新（控制台看不到）——runbook 要求先 `npm ci`。
- 预算放宽后 `src/molt/*.py` 候选上限也随之到 5 文件 / 260 行；由 sizing 卡片预算（150 行）与 sandbox/redline 双处上限共同兜底。
