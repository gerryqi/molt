# F-024 门禁可观测性（控制台）

id: F-024
parent:
title: 门禁可观测性（控制台）
status: deployed
deps: F-020, F-021, F-023

## 验收标准

- 任务详情返回并展示「门禁证据」：proof_gate / web_gate / second_opinion / web_gate_error 的最新记录（时间、动作、通过/拒绝/跳过、原因）
- 概览（/api/v1/summary）带 `budget.gates`：7 天内每个门禁的 `{ran, rejected}`，概览页显示「门禁（7 天，拒绝/总计）」
- 不改变任何门禁行为（纯观测）；i18n 双语键齐全

## 说明

`src/molt/api.py`（`_gate_items` + `get_task.gates`）、`src/molt/summary.py`（`gate_stats`）、`web/src/components/TasksView.tsx`、
`web/src/components/Overview.tsx`、`web/src/lib/types.ts`、`web/src/i18n/{zh-CN,en}.json`、fixtures；测试 `tests/test_gate_observability.py`、
`web/src/components/TasksView.test.tsx`、`Overview.test.tsx`。
