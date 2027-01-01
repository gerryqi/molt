# Runbook：控制台（web/）可演化

自演化循环现在可以改 `web/src`（组件/库/页面/i18n 字典），边界与门禁见 `docs/adr/0008-console-evolution.md`。
本文件是**人工**操作口径：怎么开启 node 门、怎么看证据、怎么回退。

## 1. 开启 node 门（每台机器一次）

node 门只有在 `web/node_modules` 存在且 `npm` 可用时才跑（`npm run lint` / `typecheck` / `vitest` / `build` / `check_bundle.py`）；
没有它静态门照常生效，但 `web/out` 不会更新（循环改的 UI 在控制台上看不见）。

```bash
cd D:/AI/molt-dev/web
npm ci --registry=https://registry.npmmirror.com --no-audit --no-fund   # 1–3 分钟，一次就够
cd .. && PYTHONPATH=src python -c "from pathlib import Path; from molt import web_gate; print(web_gate.node_available(Path('.')))"
# 期望：(True, '')
```

人工全量 web 门（比循环里的 node 门多 Playwright e2e，仍不进每条任务的验收）：

```bash
cd D:/AI/molt-dev && python scripts/tasks.py web-ci     # lint + vitest + typecheck + build + bundle + Playwright e2e
```

## 2. 看证据

```bash
sqlite3 state/ledger.sqlite "select ts, details_json from events where action in ('web_gate','web_out_published') order by id desc limit 20"
```

`web_gate` 详情字段：`ok` / `reason` / `skipped` / `web_files` / `node_ran` / `node_skipped`。
`node_ran=0` + `node_skipped='web/node_modules missing (run npm ci in web/)'` 表示只过了静态门。

任务被拒时的 `tasks.verdict` 前缀：`Web 门拒绝: web static gate: ...`（静态门）、`web node gate failed: typecheck`
（node 门失败）、`web proof gate: new test already passes on base`（新增 web 测试在基线上也通过）。

## 3. 应急开关（热生效，账本 settings 表）

- `web.node_gate=false`：跳过 node 门（只做静态门）。node 门把循环卡住/机器没装依赖时用。
- `web.build_gate=false`：node 门仍跑 lint/typecheck/vitest，但不 `next build`、也不发布 `web/out`。

控制台「系统设置 → 功能」里可切，或 API：

```bash
curl -s -X PUT http://127.0.0.1:8899/api/v1/settings -H 'Content-Type: application/json' \
  -b cookies.txt -d '{"updates": {"web.node_gate": false}}'
```

## 4. 回退一次 web 改动

```bash
cd D:/AI/molt-dev
git log --oneline -- web/src | head            # 找到要回退的合并提交
git revert -n <commit> && git commit -m "revert(web): <reason>"
cd web && npm run build && cd ..               # 重新生成 web/out（dashboard 直接托管它）
python scripts/tasks.py web-ci                 # 全量 web 门复核
```

`web/out` 是构建产物（gitignore），回退源码后必须重新 build，否则控制台仍是旧构建。

## 5. 人工保留的只读区（循环改不到，要改请开发者轨）

`web/package.json`、`web/package-lock.json`、`web/next.config.mjs`、`web/tsconfig.json`、`web/eslint.config.mjs`、
`web/vitest.config.ts`、`web/vitest.setup.ts`、`web/playwright.config.ts`、`web/postcss.config.mjs`、`web/next-env.d.ts`、
`web/src/i18n/index.tsx`、`web/src/components/LoginView.tsx`、`web/src/lib/AuthContext.tsx`；
以及前缀 `web/e2e/`、`web/src/test/`、`web/src/app/login/`、`web/src/app/users/`、`web/src/app/menus/`、既有 `*.test.tsx`。
