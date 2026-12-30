# F-013 LLM 预算与运行时设置

id: F-013
parent:
title: LLM 预算与运行时设置
status: deployed
deps: F-001

## 验收标准

- 全局日 LLM 调用上限（默认 120 次/日，UTC 日文件 `llm_budget_YYYYMMDD.json`），宿主与孵化实例共享
- `budget.day_cap`：console 覆盖（`llm.daily_budget`）> Settings/env（`MOLT_LLM_BUDGET_MAX`）> 默认；显式 0 保留
- scout / artisan / steward（review / brief / split）全部扣额度；耗尽时 scout 不调模型、steward 评审 `deferred`、brief 走确定性回退、artisan 回队列不计 attempts
- 系统设置页可热调整 scout 间隔 / 空闲阈值 / 功能开关 / 预算，写入审计（console 覆盖持久化在 `settings` 表）

## 说明

`src/molt/budget.py` + `src/molt/runtime_settings.py`（分组 scheduling / budget / features）。
