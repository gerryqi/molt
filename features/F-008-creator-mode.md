# F-008 造物主模式

id: F-008
parent:
title: 造物主模式
status: rejected
deps: F-006

## 验收标准

- 同一套内核可按种子的 mode=creator 指向独立目录，运行出独立账本与进程
- 工匠只改目标目录，锚监督目标系统并支持回滚，不得触碰 Molt 自身源码
- 从种子 + 最小骨架跑通「种子 → 功能卡 → 生成小程序 → 体检 → 回滚」

## 说明

阶段 3 实施。

## 处置（2026-12-30）

**已否决：由孵化模式（nova）覆盖**。nova 已提供独立仓库/包名、`workspace_id` 账本隔离、
独立沙箱 profile（只能改目标项目 `src/<pkg>`）、独立进程与毕业交接；creator 的意图与 nova 重叠。
`world.make_world('creator', ...)` 仅保留占位，不再单独立项；如后续需要「目标系统版本快照 +
回归闸 + 回滚」，作为 nova 的 `deploy="anchor"` 选项实现，不新开模式。
