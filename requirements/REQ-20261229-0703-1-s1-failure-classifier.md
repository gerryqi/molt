# REQ-20261229-0703-1-s1: 新建 failure_classifier 模块，覆盖已知失败模式

- id: REQ-20261229-0703-1-s1
- source: split:REQ-20261229-0703-1
- created_at: 2026-12-29T07:50:48Z
- priority: high
- status: proposed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

当前系统无法将注入事件、限速冷却、归因重放等已知失败归入具体类别，导致大量落入(未分类)。需要一个可编程的失败模式注册表。

## Acceptance Criteria

- [ ] src/molt/failure_classifier.py 中 classify_failure(error_message: str) -> str 能正确返回 'injection_suspicious'、'rate_limit_cooldown'、'regression_attribution' 三类标签
- [ ] 对未知 error_message 仍返回 '(未分类)' 作为兜底

## Possible Change Points

- 新建 src/molt/failure_classifier.py：定义 FAILURE_PATTERNS 字典（关键词→类别）和 classify_failure 函数
