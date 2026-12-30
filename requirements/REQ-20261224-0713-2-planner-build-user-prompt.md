# REQ-20261224-0713-2: planner 注入扫描接线：build_user_prompt 逐条扫描世界条目并记录可疑计数

- id: REQ-20261224-0713-2
- source: split:REQ-20261224-0645-2
- node: F-002
- created_at: 2026-12-24T07:13:09Z
- priority: medium
- status: proposed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

在 injection_scan 模块合入后，把扫描接入 planner 提示词构建并写入 LAST_PROMPT_BUDGET 计数，供 cycle_done 汇总与看板展示（B-01 第二段的后半）。

## Acceptance Criteria

- [ ] planner.build_user_prompt 生成条目区块时对每条世界条目调用 injection_scan.scan_text，并把可疑条目数写入 planner.LAST_PROMPT_BUDGET['injection_suspicious']（无条目时缺省为 0）；tests/auto 断言含注入特征的条目使计数为 1，正常条目为 0。
- [ ] 新增扫描不改变原有提示词契约：条目文本仍保留、原有 planner 相关测试全部通过，仅统计可疑数不静默丢弃；tests/auto 覆盖该行为。

## Possible Change Points

- src/molt/planner.py：build_user_prompt 调用 injection_scan.scan_text 并写入 LAST_PROMPT_BUDGET
- tests/auto 新增注入扫描接线测试
