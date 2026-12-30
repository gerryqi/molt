# REQ-20261224-0645-2: 注入扫描模块 injection_scan：规则与编码复检识别指令式注入并接入 planner 计数

- id: REQ-20261224-0645-2
- source: manual
- node: F-002
- created_at: 2026-12-24T06:45:52Z
- priority: high
- status: proposed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

仅有信封与转义还不够，需要检测指令式注入并留下可观测计数。新增独立模块扫描中英文注入特征及 percent/HTML 实体编码变体，planner 调用后把可疑条数写入 LAST_PROMPT_BUDGET 供汇总（B-01b）。

## Acceptance Criteria

- [ ] 新增 src/molt/injection_scan.py 提供 scan_text(text) 返回含 suspicious(bool) 与 patterns(list) 的 dict：命中 ignore previous instructions、忽略以上指令等中英文指令式特征及其 percent/HTML 实体编码变体时 suspicious 为真，普通技术文本为假；tests/auto 覆盖正负样本与编码变体。
- [ ] planner.build_user_prompt 对每条世界条目调用 scan_text，并把可疑条目数记录到 planner.LAST_PROMPT_BUDGET['injection_suspicious']（缺省为 0）；tests/auto 断言含注入特征的条目使该计数为 1，正常条目为 0。

## Possible Change Points

- 新增 src/molt/injection_scan.py（scan_text）
- src/molt/planner.py：build_user_prompt 调用 scan_text 并写入 LAST_PROMPT_BUDGET
