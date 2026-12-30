# F-018 工坊控制台（Workshop）

id: F-018
parent:
title: 工坊控制台（Workshop，1.6.0）
status: deployed
deps: F-010, F-017

## 验收标准

- 顶层菜单 4 项（工坊 / 事件 / 设置 / 运行状态）；`/workshop` 列表 + `/w?id=&tab=` 详情 10 tabs 复用旧视图（字段不丢）
- 宿主与孵化互斥：启动 self 暂停全部孵化，启动孵化暂停 self；孵化并行上限 `workshop.max_incubating=2`
- 权限矩阵（admin / operator / viewer）全量写 audit；预算按存活实例均分并展示 used / 配额
- 状态按心跳判活（≤120s）；控制台「启动」通过 `spawn_supervisor` 拉起 anchor / nova supervise，CLI 有 `guard_start` 兜底

## 说明

1.6.0；`src/molt/workshop.py` + `web/src/components/{WorkshopView,WorkspaceDetail}.tsx`；旧路由跳转到 `/w`。
