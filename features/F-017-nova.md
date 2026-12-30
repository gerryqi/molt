# F-017 孵化模式（Nova）

id: F-017
parent:
title: 孵化模式（Nova）
status: deployed
deps: F-006, F-001

## 验收标准

- `WorkspaceProfile`（mode self|nova）与共享账本 `workspace_id` 隔离（requirements / tasks / knowledge / seen / llm_trace / events）
- 种子播种 → 独立 git 仓库 + 脚手架（`MOLT_WORKSPACE` 命名空间）；定向投料；毕业验收 + `GRADUATION.md`
- 单实例日 LLM 额度与连续失败熔断（breaker）自动暂停；`deploy=none`（Steward 合并即发布）
- 孵化目标只能改自己的 `src/<pkg>` 与 `tests/auto/`，不得触碰 Molt 源码

## 说明

1.5.0 起；`src/molt/nova.py`、`workspace.py`；demo-todo 真机毕业。
