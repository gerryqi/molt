# F-005 锚（Anchor）

id: F-005
parent:
title: 锚（Anchor）
status: deployed
deps: F-001

## 验收标准

- 只从版本快照 state/versions/<tag>/src 启动世界发现者 / 任务管理者 / 工匠
- 发现待部署版本后停旧进程、起新版本并做心跳健康检查，成功才切 active_version
- 新版本不健康时自动回滚到上一版本并写 deploy_failed

## 说明

固定内核，不被进化中的代码修改。
