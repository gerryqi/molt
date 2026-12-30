# F-016 自省需求卡（Introspect）

id: F-016
parent:
title: 自省需求卡（Introspect）
status: deployed
deps: F-002, F-006

## 验收标准

- 世界空转超阈值且账本无待办时，从状态为 `seed` 的功能树节点生成「节点缺口」需求卡（cooldown / 每日上限 / 审计）
- 节点状态非 `seed`（已部署 / 已否决等）不再生成需求卡
- 卡通过正常 scout→steward 流程进入闭环（source=introspect）

## 说明

`src/molt/introspect.py`；F-008 否决后缺口卡落到 F-009。
