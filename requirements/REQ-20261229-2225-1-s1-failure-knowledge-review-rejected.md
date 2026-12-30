# REQ-20261229-2225-1-s1: 新建 failure_knowledge 模块沉淀 review_rejected 根因

- id: REQ-20261229-2225-1-s1
- source: split:REQ-20261229-2225-1
- created_at: 2026-12-29T22:29:35Z
- priority: high
- status: proposed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

原需求要求将根因分析写入 docs，但 docs 路径不可写；改为在 src/molt/ 中以结构化知识模块承载聚类结论，使其可被 planner 查询。

## Acceptance Criteria

- [ ] tests/auto/test_review_rejected_knowledge.py 中 assert 导入 src.molt.failure_knowledge 后能查询到 'review_rejected' 类别且返回非空 pattern 列表
- [ ] failure_knowledge.PATTERNS 至少包含 3 条来自真实样例的共性触发模式（如'网闸前移拦截类任务被驳回'）

## Possible Change Points

- 新建 src/molt/failure_knowledge.py：定义 PATTERNS dict 与 lookup(category) 函数
- 新建 tests/auto/test_review_rejected_knowledge.py：验证模块可导入、lookup 返回结构正确
