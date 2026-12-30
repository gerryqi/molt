# REQ-20261224-0234-2: verdict 通过后抽查重跑：防 Winner's Curse 式乐观判定

- id: REQ-20261224-0234-2
- source: arxiv
- source_url: http://arxiv.org/abs/2612.35155v1
- node: F-003
- created_at: 2026-12-24T02:34:28Z
- priority: medium
- status: proposed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

Winner's Curse 说明，只依据单次观察到的最大增益做接受判断，会高估候选的质量；Molt 的 verdict 由 LLM 解读一次测试输出，可能因日志陈旧或单次偶然通过而过于乐观。

## Acceptance Criteria

- [ ] 判定通过后，系统从改动涉及或输出中引用的测试里抽取至少 1 条重跑；如果重跑失败，就把该验收判定记为失败，并把重跑输出写入 verdict 证据，而不是直接合并。
- [ ] 新增 tests/auto/test_verdict_recheck.py：伪造重跑失败时返回未通过；重跑成功时保持通过，并记录抽查到的测试名与结果。

## Possible Change Points

- src/molt/planner.py 判定通过后的抽查重跑钩子
- 新增 src/molt/recheck.py 选择测试并重跑的辅助函数
