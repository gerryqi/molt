# F-022 重复失败派单提示

id: F-022
parent:
title: 重复失败派单提示
status: deployed
deps: F-003, F-015

## 验收标准

- 同一 workspace、7 天内同一 `failure_class` 的 failed/rejected 任务 ≥2 次即视为重复
- 派单时把该类的固定对策追加到 `tasks.instructions`，并写审计 `repeat_failure_hint`
- 静态文本：不阻塞派单、不放宽任何门禁

## 说明

`src/molt/repeat_failures.py`（`repeated_classes`/`hint_lines`/`hint_block`）、`src/molt/steward.py::create_task_for_requirement`。
