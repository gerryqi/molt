# 固定回放集评测报告：b04-baseline-9

离线确定性回放：读取固定回放集与账本历史任务结果，不联网、不调用真实 LLM。

## 摘要

- 回放集：b04-baseline-9（manifest sha256 `b2243c1a34f702f8adb922c4b36b2dace61073e3314edca8220accff25b315c5`）
- 重复次数：3；账本事件高水位：#506
- 解题率（solve_rate）逐次：1.000, 1.000, 1.000；均值 1.000；标准差 0.000；CV 0.000（阈值 0.15）
- 结论：可下结论（CV ≤ 阈值）（`baseline_recorded`）
- 任务总数：39；状态分布：failed=10, merged=18, rejected=6, superseded=5

## failure_class 分布（失败/驳回任务）

| failure_class | 次数 |
|---|---|
| model_truncated | 9 |
| review_rejected | 5 |
| rules_rejected | 2 |

## shortcut 标记

未发现 shortcut 标记。

## 九题明细

| 需求卡 | 标题 | 状态 | 已解决 | 任务数 | failure_class | shortcut |
|---|---|---|---|---|---|---|
| REQ-20261223-0907-1 | 自修改验收闸门：分离可见测试与隐藏规格审计，拒绝"拟合测试"的违规补丁 | split | 是 | 10 | model_truncated=3, review_rejected=1, rules_rejected=1 | — |
| REQ-20261223-0907-2 | 自我评测基准防投毒：基准清单签名、来源溯源与干净留出集 | split | 是 | 12 | model_truncated=4, review_rejected=3, rules_rejected=1 | — |
| REQ-20261223-0907-3 | 失败复现经验库：把"重试成功"的恢复轨迹沉淀为可检索记忆，用于修正技能与提示词 | split | 是 | 11 | model_truncated=2, review_rejected=1 | — |
| REQ-20261224-1000-1 | arXiv 外部 ID 归一化，同一论文不同版本不重复成卡 | deployed | 是 | 1 | — | — |
| REQ-20261224-1000-2 | arXiv 增量抓取窗口与游标，避免两轮之间新论文被漏掉 | deployed | 是 | 1 | — | — |
| REQ-20261224-1000-3 | 草稿批内与跨批去重接入真实流程 | deployed | 是 | 1 | — | — |
| REQ-20261224-1000-4 | LLM 失败时不标记 seen，避免一次模型抖动丢掉整批新条目 | deployed | 是 | 1 | — | — |
| REQ-20261224-1000-5 | Scout 侧规模红线与来源/路径规则前置过滤草稿 | deployed | 是 | 1 | — | — |
| REQ-20261224-1000-6 | cycle_done 审计补诊断字段与源健康统计 | deployed | 是 | 1 | — | — |

## 复跑方式

```bash
PYTHONPATH=src E:/Python/Python312/python scripts/eval_replay.py --ledger state/ledger.sqlite --set docs/evals/replay_set.json --state-dir state --repeats 3 --threshold 0.15 --report docs/evals/replay-report.md --baseline docs/evals/baseline.json --write-ledger
```
