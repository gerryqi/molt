# F-023 控制台可演化（web/）

id: F-023
parent:
title: 控制台可演化（web/）
status: deployed
deps: F-010, F-012, F-019

## 验收标准

- 自演化循环可改 `web/src` 的组件/库/页面/i18n 字典；构建配置、登录/用户/菜单页面、既有测试与 e2e 只读（代码级）
- 涉及 `web/` 的候选过静态门（i18n 对齐 + 无 CJK 字面量 + 新测试有 import/expect）
- 有 `web/node_modules` 时过 node 门（lint/typecheck/vitest/build/首屏预算）+ 新 web 测试 base-fail 证明；无工具链则 skipped 不阻塞
- 合并后把构建好的 `web/out` 发布到 `repo/web/out`；开关 `web.node_gate` / `web.build_gate`
- 预算 5 文件 / 260 行（sizing 卡片预算不变），`web_gate.py` 已冻结

## 说明

`src/molt/workspace.py`（editable_prefixes / readonly_patterns / web 冻结名单）、`src/molt/sandbox.py::_check_path`、
`src/molt/web_gate.py`（check/node_checks/base_fail_check/i18n_problems/cjk_violations）、`src/molt/steward.py::review_task`、
`docs/adr/0008-console-evolution.md`、`docs/runbooks/web-evolution.md`。
