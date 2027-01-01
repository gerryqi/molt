# F-025 门禁拒绝独立失败分类（gate_rejected）

id: F-025
parent:
title: 门禁拒绝独立失败分类（gate_rejected）
status: deployed
deps: F-020, F-021, F-023, F-024

## 验收标准

- `failure_taxonomy.FAILURE_CLASSES` 新增 `gate_rejected`，与 `review_rejected`（LLM 验收/证据/回归/抽查）区分开
- 触发条件（确定性）：diff guard（反作弊守卫）、证明门、Web 门、独立第二意见、验收路径预检（`acceptance_precheck`）
- steward 拒绝任务时把 `gate_failed` 传给 `classify_task`，任务表 `failure_class` 落到 `gate_rejected`
- 原因文本也能归类（`证明门拒绝` / `Web 门拒绝` / `第二意见拒绝` / `反作弊 diff 守卫` / 验收预检文案）
- 双语标签 `failureClass.gate_rejected`

## 说明

`src/molt/failure_taxonomy.py`（FAILURE_CLASSES + _RULES + `classify_task(gate_failed=...)`）、`src/molt/steward.py::review_task`
（预取 `missing_new`、`second_rejected` 标志、`gate_failed=`）、`web/src/i18n/{zh-CN,en}.json`；测试 `tests/test_failure_taxonomy.py`、
`tests/test_review_gates_wiring.py`（三处门禁拒绝均断言 `failure_class == gate_rejected`）。

注意：抽查重跑（W-03）与回归守卫（W-07）仍归 `review_rejected`（属验收复核，不属确定性门禁）。
