# REQ-20261229-2241-1-s1: World 层新增 failure_class 统计接口

- id: REQ-20261229-2241-1-s1
- source: split:REQ-20261229-2241-1
- created_at: 2026-12-29T22:54:15Z
- priority: high
- status: proposed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

为后续验证 review_rejected 失败率下降提供可查询的数据基础，当前 world 层缺少按 failure_class 分组的统计能力。

## Acceptance Criteria

- [ ] world.py 新增 get_failure_class_stats() 方法，返回 dict 如 {'review_rejected': 18, 'timeout': 5}，数据来源于 world 内部维护的任务记录列表
- [ ] tests/auto/test_world_failure_stats.py 构造若干任务记录后调用该接口，断言分组计数正确，测试通过

## Possible Change Points

- src/molt/world.py: 新增 get_failure_class_stats() 方法，遍历内部 task_records 按 failure_class 聚合计数
