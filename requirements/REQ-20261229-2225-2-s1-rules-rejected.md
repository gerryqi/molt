# REQ-20261229-2225-2-s1: 新建 rules_rejected 模式分析模块

- id: REQ-20261229-2225-2-s1
- source: split:REQ-20261229-2225-2
- created_at: 2026-12-29T22:41:16Z
- priority: high
- status: proposed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

将 3 次失败样例的共性（范围过大、前置条件缺失、验收标准未覆盖需求）编码为可复用的模式匹配器，替代原来只能事后写文档的根因分析。

## Acceptance Criteria

- [ ] tests/auto/test_rejection_analyzer.py 通过：输入 3 条样例描述字符串，analyze() 返回非空 patterns 列表且每条含 rule_id 字段
- [ ] 模块仅 import 标准库（re、dataclasses），无外部依赖

## Possible Change Points

- 新建 src/molt/rejection_analyzer.py：定义 RejectionPattern dataclass、KNOWN_PATTERNS 列表（含 scope_too_broad / missing_precondition / uncovered_criteria 三条规则）、analyze(text) 函数
- 新建 tests/auto/test_rejection_analyzer.py：用 3 条样例文本调用 analyze 并断言命中规则数 ≥1
