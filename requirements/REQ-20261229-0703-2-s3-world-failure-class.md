# REQ-20261229-0703-2-s3: world 层暴露 failure_class 统计接口供闸门验证

- id: REQ-20261229-0703-2-s3
- source: split:REQ-20261229-0703-2
- created_at: 2026-12-29T07:03:53Z
- priority: medium
- status: proposed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

原始验收要求「后续同类失败率可用 tasks 表 failure_class 统计验证」，但 evaluation/ 路径不可写。改为在 world.py 提供 get_failure_stats(class_name) 只读方法，使测试可直接断言过滤/闸门生效后 failure_class='tests_failed' 计数不再增长，等价于原统计验证需求。

## Acceptance Criteria

- [ ] world.py 新增 get_failure_stats(class_name: str) -> int，返回对应 failure_class 的计数
- [ ] tests/auto/test_failure_stats.py 验证：模拟 3 条 tests_failed 记录后 get_failure_stats('tests_failed') == 3；经 retry_gate 拦截后再次调用仍为 3（未新增）

## Possible Change Points

- src/molt/world.py 新增 get_failure_stats 方法
