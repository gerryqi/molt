# REQ-20261229-2136-1-s3: scout 暴露 failure_class 统计接口并补全集成测试

- id: REQ-20261229-2136-1-s3
- source: split:REQ-20261229-2136-1
- created_at: 2026-12-29T21:58:03Z
- priority: medium
- status: proposed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

需求验收要求'后续同类失败率可用 tasks 表 failure_class 统计验证'，需在 scout 提供查询入口并在同一测试文件中串联三步形成端到端验证。

## Acceptance Criteria

- [ ] scout.failure_class_stats(tasks) 返回 {class_name: count} 字典，tests 断言对 mock 数据统计正确
- [ ] tests/auto/test_failure_cluster.py 中新增 test_end_to_end：构造含 review_rejected 的任务列表 → cluster_by_class 分组 → pre_gate_check 拦截 → failure_class_stats 统计拦截前后数量变化，全链路通过

## Possible Change Points

- 修改 src/molt/scout.py：新增 failure_class_stats(tasks) 函数
- 追加 tests/auto/test_failure_cluster.py 中 test_end_to_end 用例
