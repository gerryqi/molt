# REQ-20261229-2225-1-s2: planner 新增 pre_gate_check 接入 failure_knowledge 拦截已知驳回模式

- id: REQ-20261229-2225-1-s2
- source: split:REQ-20261229-2225-1
- created_at: 2026-12-29T22:29:35Z
- priority: high
- status: proposed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

已有 pre_gate_check 仅做形式校验，未利用聚类知识；接入后可在任务生成阶段即拦截高概率被 review_rejected 的输出。

## Acceptance Criteria

- [ ] tests/auto/test_review_rejected_knowledge.py 中构造一条匹配已知驳回模式的候选任务，assert planner.pre_gate_check 返回 (False, reason) 且 reason 包含 'review_rejected'
- [ ] pre_gate_check 对不匹配任何已知模式的正常任务仍返回 (True, None)，无回归

## Possible Change Points

- 修改 src/molt/planner.py：在现有 pre_gate_check 中 import failure_knowledge 并逐条匹配候选任务文本，命中则拦截
- 修改 tests/auto/test_review_rejected_knowledge.py：追加正向拦截用例与负向放行用例
