# REQ-20261230-0256-1: 复盘失败聚类「review_rejected」（9 次）并加固对应闸门

- id: REQ-20261230-0256-1
- source: intrinsic
- created_at: 2026-12-30T02:56:10Z
- priority: medium
- status: proposed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

任务表中失败/驳回类为 review_rejected 的任务已累计 9 次，近期样例：新建 failure_classifier 模块，覆盖已知失败模式、编写自动化测试验证分类覆盖率与闸门行为、编写自动化测试验证分类覆盖率与闸门行为。同一失败类反复出现说明现有网闸/流程对该模式只能拦截、不能避免，重复产出即浪费评审与算力。

## Acceptance Criteria

- [ ] 对 review_rejected 聚类给出根因分析（写入 docs 或知识层）
- [ ] 落地至少一项预防措施（网闸前移检查、提示词约束或流程修正）
- [ ] 后续同类失败率可用 tasks 表 failure_class 统计验证

## Possible Change Points

- 聚类样例任务的共性分析
- 对应闸门前移或约束加固
- 复盘结论沉淀为知识条目
