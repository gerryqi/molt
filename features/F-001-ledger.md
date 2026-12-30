# F-001 账本与审计（Ledger）

id: F-001
parent:
title: 账本与审计（Ledger）
status: deployed
deps:

## 验收标准

- 唯一共享知识库 SQLite，含需求 / 任务 / 产物 / 知识 / 事件 / 种子 / 功能树
- 事件表按哈希链追加，可校验 audit_ok
- 多进程安全：WAL + 任务租约

## 说明

所有角色通过 Ledger 交换上下文；Scout 探查前先读自己的快照。
