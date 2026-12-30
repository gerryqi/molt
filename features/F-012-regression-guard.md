# F-012 回归守卫与基线缓存

id: F-012
parent:
title: 回归守卫与基线缓存
status: deployed
deps: F-003, F-005

## 验收标准

- Steward 合并前跑回归套件，对照 active 版本的基线缓存；有回归即拒收并写审计
- Anchor 部署后复跑并保存基线（`state/baselines/<version>.json`）；基线失败触发回滚
- 基线缓存缺失时按需生成，不阻塞主流程

## 说明

W-07 接线：`src/molt/regression.py`，steward.review_task + anchor 部署闸。
