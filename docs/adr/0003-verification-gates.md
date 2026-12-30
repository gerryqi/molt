# ADR 0003：验证闸门体系（证据逐字、反作弊 diff、抽查重跑、回归守卫与基线缓存）

- 状态：已采纳（W-01/W-02/W-03/W-07，2026-12-24）
- 关联：`src/molt/steward.py`、`src/molt/verdict_evidence.py`、`src/molt/verifier_guard.py`、`src/molt/world.py`、`src/molt/regression.py`、`src/molt/anchor.py`

## 背景

LLM 评审可能编造证据、被“只改测试/删断言”的补丁骗过，或在测试集薄弱时让回归通过；Winner's Curse 与部署后漂移需要机器闸门兜底。

## 决策

Steward 合并前依次执行（LLM 只能降级、不能越权）：

1. **W-02 反作弊 diff 守卫**：先取 commit diff，`verifier_guard.flag_verification_bypass` 命中 `removed_assertion` / `modified_non_auto_test` / `tests_only_no_src` 时跳过 LLM 直接 rejected，审计记 `guard_markers`。
2. **W-01 证据逐字闸**：LLM satisfied=true 必须给出 `items[{id,artifact,quote}]`，`check_verdict_evidence` 在产物（`diff.patch`/`tests.log`/归档 artifacts）中逐字匹配（CRLF/空白/去 diff 前缀标准化 + 别名）；未命中强制 satisfied=false，审计记 `evidence_unverified`/`evidence_items`。评审提示要求避开耗时行（`Ran N tests in X.XXXs`），防止模型改写数字。
3. **W-03 抽查重跑**：`world.accept_verdict`（`recheck_verdict` + `extract_changed_files`）在 worktree 子进程重跑改动中的测试文件；失败走 rejected，审计记完整 `recheck`。
4. **W-07 回归守卫**：`regression.run_suite`（子进程分别跑 `tests` 与 `tests/auto`，`PYTHONPATH=src_dir` 或 `worktree/src`）产出 `{test_id: ok}`；`regression_guard(baseline, candidate)` 把「基线通过而候选失败或缺失」判为回归；Steward 合并前对比 active 版本基线（`state/baselines/<version>.json` 缓存，缺失则计算并写入），拒绝时审计记 `regression_failed`。
5. **Anchor 部署后复跑与回滚**：`handle_pending` 健康检查通过后计算/读取候选版本基线并与上一版对比；回归则审计 `deploy_regression_failed` 并回滚 prev 快照，保留 `deploy_failed` 元数据供 Steward 阻塞需求。Anchor 启动时为 active 版本预热基线（~12s）。
6. 失败归因：`failure_taxonomy` 六类（tests_failed/model_truncated/rules_rejected/review_rejected/budget_exhausted/deploy_failed）写 `tasks.failure_class` 与审计，供回放报告统计。

## 后果

- 证据闸在生产多次真实拒收（伪造/改写引文）并自动重派；回归门禁在部署时生效（baseline 缓存 3 份）。
- 评审/部署耗时增加（完整测试 ~12s/次，部署门禁一次）；单测通过注入 fake runner/基线缓存保持快：`tests/test_guard_wiring.py` 11 项、`tests/contract` 16 项。
- 已知基线：四入口模块覆盖率 steward 73% / anchor 69% / scout 77% / artisan 77%（主套+auto 合计 81%），后续可补 contract 用例。
