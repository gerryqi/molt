# REQ-20261229-2241-1-s3: Planner 层新增 pre_gate_check 接入失败模式知识

- id: REQ-20261229-2241-1-s3
- source: split:REQ-20261229-2241-1
- created_at: 2026-12-29T22:54:15Z
- priority: medium
- status: proposed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

将网闸前移，在任务提交前调用 world 的失败模式知识进行匹配拦截，避免重复产出 review_rejected 类任务。

## Acceptance Criteria

- [ ] planner.py 新增 pre_gate_check(task: dict) -> tuple[bool, str] 函数，调用 world.lookup_failure_patterns 匹配，命中时返回 (False, reason)
- [ ] tests/auto/test_planner_pre_gate.py 预先在 world 中注册含特定关键词的失败模式，构造命中/未命中两种 task 分别断言 pre_gate_check 返回 True 或 False，测试通过

## Possible Change Points

- src/molt/planner.py: 新增 pre_gate_check 函数，内部 import world 模块并调用 lookup_failure_patterns
