# REQ-20261224-0713-1: 注入扫描模块 injection_scan：scan_text 规则与编码复检（纯模块 + 单测）

- id: REQ-20261224-0713-1
- source: split:REQ-20261224-0645-2
- node: F-002
- created_at: 2026-12-24T07:13:09Z
- priority: high
- status: proposed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

B-01 的第二段拆成两张最小卡：先独立交付注入扫描模块（无 planner 改动，输出体积小、易通过 JSON 约束），再由下一张卡接入 planner 计数。

## Acceptance Criteria

- [ ] 新增 src/molt/injection_scan.py 提供 scan_text(text) 返回含 suspicious(bool) 与 patterns(list) 的 dict：命中 ignore previous instructions、忽略以上指令等中英文指令式特征时 suspicious 为真，普通技术文本返回 False；tests/auto 覆盖正负样本。
- [ ] scan_text 对 percent 编码与 HTML 实体编码后的同一注入文本复检仍判 suspicious 为真且 patterns 非空；tests/auto 覆盖编码变体用例。

## Possible Change Points

- 新增 src/molt/injection_scan.py（scan_text）
- tests/auto 新增注入扫描测试
