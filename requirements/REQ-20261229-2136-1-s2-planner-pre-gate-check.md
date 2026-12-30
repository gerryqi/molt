# REQ-20261229-2136-1-s2: planner 新增 pre_gate_check 网闸前移拦截

- id: REQ-20261229-2136-1-s2
- source: split:REQ-20261229-2136-1
- created_at: 2026-12-29T21:58:03Z
- priority: high
- status: proposed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

仅拦截不预防等于浪费算力；在 planner 提交任务前调用 failure_review 知识库，对命中已知 rejection 模式的任务提前告警或拒绝，减少重复评审。

## Acceptance Criteria

- [ ] planner.pre_gate_check(task_dict) 对匹配 REJECTION_PATTERNS 中 review_rejected 规则的任务返回 (False, reason) 即拦截
- [ ] 不匹配的任务返回 (True, None) 正常放行；tests 中覆盖至少1个命中样例+1个放行样例

## Possible Change Points

- 修改 src/molt/planner.py：新增 pre_gate_check() 函数，内部 import failure_review.REJECTION_PATTERNS 做关键词/结构匹配
