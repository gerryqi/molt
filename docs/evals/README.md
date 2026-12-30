# 评测工程（E2-2 / B-04）：固定回放集、失败归因与 CV 门

本目录是 B-04「评测工程落地」与 E2-2 的产物：确定性失败归因模块、固定 9 题回放集、离线回放脚本与基线报告。

## 文件

- `replay_set.json`：固定回放集 `b04-baseline-9`（冻结输入），含三张 `REQ-20261223-0907-*` 父卡与六张 `REQ-20261224-1000-*` 卡（标题/节点/来源/验收/改动点快照）。manifest sha256 = `b2243c1a34f702f8adb922c4b36b2dace61073e3314edca8220accff25b315c5`
- `replay-report.md`：回放报告（`failure_class` 分布、CV 值、shortcut 标记、九题明细）
- `baseline.json`：机器可读基线（同报告摘要 + 逐题摘要），入库基线数字以此为准

代码：`src/molt/failure_taxonomy.py`（六类确定性归因）、`src/molt/eval_replay.py`（回放核心）、`scripts/eval_replay.py`（CLI）。测试：`tests/test_failure_taxonomy.py`、`tests/test_eval_replay.py`。

## failure_class 六类确定性归因

`src/molt/failure_taxonomy.py` 提供 `classify(reason)` 与 `classify_task(reason, tests_ok=, guard_markers=, recheck_failed=, regression_failed=)`，优先级：

1. `budget_exhausted`（预算耗尽，如 `budget exhausted` / `预算`）
2. `model_truncated`（模型输出非法/截断/空内容：`invalid json`、`output truncated`、`empty content`、`Review unavailable` 等）
3. `rules_rejected`（沙箱规则：`path is frozen`、`new file path not allowed`、`change too large`、`forbidden reference` 等）
4. `deploy_failed`（`deploy failed` / `missing snapshot` / `deploy regression`）
5. `tests_failed`（机器测试失败：`tests failed`、`checks failed`、evidence `tests_ok=False`）
6. `review_rejected`（评审/证据/抽查重跑/回归守卫驳回，兜底类）

接线：`artisan.process_task` 失败写 `tasks.failure_class` 与 `task_failed` 审计；`steward.review_task` 驳回写 `tasks.failure_class` 与 `task_rejected` 审计；`anchor` 的 `deploy_failed` / `deploy_regression_failed` 审计带 `failure_class=deploy_failed`；`artisan`/`planner` 的 `budget_exhausted` 审计带 `failure_class=budget_exhausted`。

## 回放与 CV 门

```bash
PYTHONPATH=src E:/Python/Python312/python scripts/eval_replay.py \
  --ledger state/ledger.sqlite --set docs/evals/replay_set.json --state-dir state \
  --repeats 3 --threshold 0.15 \
  --report docs/evals/replay-report.md --baseline docs/evals/baseline.json --write-ledger
```

- 离线确定性：只读固定回放集 + 账本历史任务结果 + `state/artifacts/` 归档产物，不联网、不调用真实 LLM，可重复复跑。
- 已解决判定：需求状态 `deployed`；若为 `split` 父卡，则其所有 `-s*` 子需求均 `deployed` 才算已解决。
- 解题率（solve_rate）= 已解决卡数 / 9；连续 `--repeats` 次（默认 3）计算均值、总体标准差（`statistics.pstdev`）与 CV = std/mean。
- **CV 门**：CV > 阈值（默认 0.15）时 `conclusive=false`、`conclusion=inconclusive_cv_too_high`，CLI 退出码 2，报告写明「CV 超阈值，不作结论」。确定性回放的期望 CV 为 0；门用于拦截未来引入随机性/噪声样本时的过度解读。
- shortcut 标记：`verifier_guard.flag_verification_bypass` 三类（`removed_assertion` / `modified_non_auto_test` / `tests_only_no_src`）扫描归档 `diff.patch`；`hidden_audit_token` 扫描新增 `src/` 行（排除 `hidden_audit.py`/`hidden_audit_cases.py` 专用存储模块）以及任务结果/评审结论文字中出现隐藏审计用例 id（`AUDIT-CASE-001` 等）；tests/ 与测试日志中的审计语料不计为捷径。

## 首次基线（2026-12-24，账本事件 #507 `developer/eval_replay`，`eval:b04-baseline-9`）

- solve_rate：1.000, 1.000, 1.000 → 均值 1.000，标准差 0.000，**CV 0.000**（阈值 0.15，`baseline_recorded`，可下结论）
- 任务总数 39：`failed=10`、`merged=18`、`rejected=6`、`superseded=5`
- failure_class 分布：`model_truncated=9`、`review_rejected=5`、`rules_rejected=2`（`tests_failed` / `budget_exhausted` / `deploy_failed` 在该批历史中为 0）
- shortcut 标记：0（无 `removed_assertion` / `modified_non_auto_test` / `tests_only_no_src` / `hidden_audit_token`）
- 账本事件高水位：`#506`（回放读取时）

说明：0907 三张父卡当时自行过大被拆成子卡，历史父任务里的 `model_truncated`（早期模型输出非法/截断）是当时的主要失败原因；1000-1..6 六张卡均一次通过。

## 解读注意

- 该基线衡量「固定 9 题在当前历史证据下的最终解决率与失败构成」，不是在线模型能力的统计显著性结论（确定性回放 std=0）；若未来接入多次真实采样回放，CV 门会按阈值拒判。
- 回放报告由 `scripts/eval_replay.py` 重新生成；更新 `replay_set.json` 后 manifest sha256 会变化，需同步更新本文件与 MILESTONES 记录。
