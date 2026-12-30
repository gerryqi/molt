# 回滚演练记录（E3-1）

- 演练时间（UTC）：2026-12-30T02:35:34+00:00 → 2026-12-30T02:35:35+00:00
- 代码版本：git HEAD `df8e6d7`；Python 3.12.4（Windows-10-10.0.19045-SP0）
- 执行命令：`bash scripts/rollback_drill.sh --record docs/runbooks/rollback-drill.md`
- 隔离性：在临时 git 仓库 + 临时 Ledger 中运行，未触碰 live 账本 / 快照 / 进程（工作区已清理）
- 结果：PASS（4/4 步通过；审计链校验 `verify_audit=True`）

## 演练步骤

| # | 步骤 | 结果 | 详情 |
|---|---|---|---|
| 1 | 健康部署切换 | PASS | active=vD-NEW previous=vD-PREV deploy_ok=1 |
| 2 | 回归基线触发回滚 | PASS | active=vD-PREV deploy_failed=vD-NEW failed=['tests.test_drill_base.BaseTest.test_ok'] restarts=2 |
| 3 | 缺快照拒绝部署 | PASS | active=vD-PREV deploy_failed=vD-MISSING restarts=0 |
| 4 | 手工回退（pending 指向旧版本） | PASS | active=vD-PREV previous=vD-NEW deploy_ok+1 |

## 覆盖的 Anchor 门禁

- 健康部署：`handle_pending` 校验快照 → 启动候选 → 基线对比无回归 → 切换 active/previous、清 pending、审计 `deploy_ok`。
- 回归回滚：候选基线使上一版已通过测试失败 → 审计 `deploy_regression_failed`（含 failed 测试 id 与 `failure_class=deploy_failed`）→ 按 prev 快照重启并置 `deploy_failed` 供 Steward 阻塞需求。
- 缺快照拒绝：pending 快照目录缺失 → 不启动、不切换，写 `deploy_failed`。
- 手工回退：把 pending 指向旧版本快照 → 视为一次正常切换（含基线门禁）并可再切回。
- 每一步后均校验账本审计哈希链 `verify_audit=True`。

## 日常使用

```bash
bash scripts/rollback_drill.sh --record docs/runbooks/rollback-drill.md
```

发版前与变更回滚路径（steward/anchor/基线缓存）后重跑演练并提交本记录。
