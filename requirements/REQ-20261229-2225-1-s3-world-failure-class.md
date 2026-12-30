# REQ-20261229-2225-1-s3: world 层记录 failure_class 统计接口供后续验证失败率下降

- id: REQ-20261229-2225-1-s3
- source: split:REQ-20261229-2225-1
- created_at: 2026-12-29T22:29:35Z
- priority: medium
- status: proposed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

验收标准要求可用 tasks 表 failure_class 统计验证效果，需在 world 层暴露查询接口，使后续自动化测试或人工复核能直接调用。

## Acceptance Criteria

- [ ] src/molt/world.py 中新增 count_failure_class(tasks, category) 返回匹配计数；tests/auto/test_review_rejected_knowledge.py 中用构造列表 assert 计数正确
- [ ] count_failure_class 对不存在的 category 返回 0 而非抛出异常

## Possible Change Points

- 修改 src/molt/world.py：新增 count_failure_class 纯函数
- 修改 tests/auto/test_review_rejected_knowledge.py：追加 count_failure_class 边界用例
