# F-020 行为证明门

id: F-020
parent:
title: 行为证明门（新增测试须在基线失败）
status: deployed
deps: F-011, F-012

## 验收标准

- 合并前把候选新增的 `tests/auto/test_*.py` 在 merge-base 的 detached worktree 上重跑：基线也通过 → 拒绝（证明无效）
- 候选 worktree 上新增测试必须通过；git/环境异常返回 `skipped`，不阻塞合并
- 结果写审计事件 `proof_gate`（ok/reason/skipped/files/head/base）
- 运行时开关 `steward.proof_gate`（默认开）

## 说明

`src/molt/proof_gate.py`（`added_test_files`/`run_test_file`/`summarize`/`evaluate`/`check`）、`src/molt/steward.py::review_task`；
门禁模块已加入 frozen kernel（`workspace.SELF_FROZEN` + `scripts/redline_check.py::EXPECTED_FROZEN`）。
