# REQ-20261229-2136-1-s1: 新建 failure_review 模块：聚类分析与内嵌知识库

- id: REQ-20261229-2136-1-s1
- source: split:REQ-20261229-2136-1
- created_at: 2026-12-29T21:58:03Z
- priority: high
- status: proposed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

review_rejected 重复6次说明缺少结构化根因沉淀，需在可写路径 src/molt/ 内以代码+数据结构替代 docs 写入，为后续闸门提供判定依据。

## Acceptance Criteria

- [ ] tests/auto/test_failure_cluster.py 中可导入 failure_review.cluster_by_class(tasks) 并按 failure_class 正确分组返回 {class_name: [task_ids]}
- [ ] failure_review.REJECTION_PATTERNS 至少包含 'review_rejected' 对应的规则条目（含 keyword/结构特征），且为纯 Python 数据可被后续模块消费

## Possible Change Points

- 新建 src/molt/failure_review.py：cluster_by_class() 分组函数 + REJECTION_PATTERNS 列表
- 新建 tests/auto/test_failure_cluster.py：验证分组正确性与知识库结构
