# F-003 任务管理者（Steward）

id: F-003
parent:
title: 任务管理者（Steward）
status: deployed
deps: F-001

## 验收标准

- 按优先级与验收条数挑选待处理需求，用 LLM 生成工单并派给工匠
- 对完成的任务重跑测试并让 LLM 按验收标准判定，通过才合并
- 合并后打版本快照并请求部署；部署失败自动处理并把需求标阻塞

## 说明

失败两次的需求进入 blocked 并写入经验。
