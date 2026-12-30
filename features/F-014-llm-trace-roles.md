# F-014 LLM 轨迹与角色控制台

id: F-014
parent:
title: LLM 轨迹与角色控制台
status: deployed
deps: F-001, F-010

## 验收标准

- `llm_trace` 落账（role / task_id / purpose / model / tokens / elapsed / ok / preview 脱敏，保留 5000 条）
- 角色详情：概览 / 轨迹 / 工作项 / 日志；轨迹支持按任务分面筛选；任务弹框展示执行过程时间线
- 版本页展示 CHANGELOG 段落，回滚仅作用于当前 active 版本

## 说明

1.3.0 起；`/api/v1/role*`、`/api/v1/tasks/{id}/trace`、`?workspace=` 作用域（1.6.0）。
