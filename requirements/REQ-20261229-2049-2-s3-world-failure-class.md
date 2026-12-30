# REQ-20261229-2049-2-s3: world 层添加 failure_class 统计方法

- id: REQ-20261229-2049-2-s3
- source: split:REQ-20261229-2049-2
- created_at: 2026-12-29T20:55:34Z
- priority: medium
- status: proposed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

为后续验证同类失败率下降提供数据基础，在 world 中记录被闸门拦截和被 review_rejected 的按类计数。

## Acceptance Criteria

- [ ] world.py 中存在 record_failure(failure_class: str, count: int = 1) 方法
- [ ] world.py 中存在 get_failure_stats() -> dict[str, int] 方法，返回各类累计计数

## Possible Change Points

- 修改 src/molt/world.py，新增 _failure_counter: dict[str,int] 及 record_failure / get_failure_stats 方法
