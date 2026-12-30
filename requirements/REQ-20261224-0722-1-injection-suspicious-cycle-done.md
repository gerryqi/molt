# REQ-20261224-0722-1: 注入事件落账与周期汇总：injection_suspicious 事件 + cycle_done 计数

- id: REQ-20261224-0722-1
- source: manual
- node: F-002
- created_at: 2026-12-24T07:22:22Z
- priority: high
- status: proposed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

B-01 第三段：注入扫描已接入提示词但命中结果无处可查。把可疑条目落成 injection_suspicious 审计事件并在 cycle_done 汇总计数，供看板 /sources 注入区与运维排查使用。

## Acceptance Criteria

- [ ] planner.build_user_prompt 把被 scan_text 判为可疑的条目记录为 LAST_PROMPT_BUDGET['injection_items']（列表元素含 idx 与 source）；planner.generate_requirements 在该列表非空且 ledger 存在时写一条 action='injection_suspicious' 的审计事件（entity='planner:items'，details 含 count 与 items），为空时不写；tests/auto 断言含注入特征条目产生 1 条事件且 details.count=1，正常条目 0 条。
- [ ] scout.run_cycle 的 cycle_done 审计 details 新增 injection_suspicious 字段（取 planner.LAST_PROMPT_BUDGET.get('injection_suspicious', 0)），tests/auto 断言含注入特征条目使该字段为 1、正常条目为 0。

## Possible Change Points

- src/molt/planner.py：build_user_prompt 记录 LAST_PROMPT_BUDGET['injection_items']，generate_requirements 写 injection_suspicious 审计事件
- src/molt/scout.py：cycle_done details 增加 injection_suspicious 计数
