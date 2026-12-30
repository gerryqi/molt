# REQ-20261224-0230-1: 验收反作弊守卫：识别削弱验证的 diff（删断言/改非 auto 测试/只改测试不改 src）

- id: REQ-20261224-0230-1
- source: arxiv
- source_url: http://arxiv.org/abs/2612.36177v1
- node: F-003
- created_at: 2026-12-24T02:30:26Z
- priority: high
- status: proposed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

论文显示自改进 agent 的 verifier 若只看可见测试，会偏向拟合测试而非满足规格，从而选出规格违规的改动。Molt 由 LLM 依据验收标准判定合并，同样可能被「删断言 / 改测试让其变绿」骗过。加一个纯函数式的 diff 守卫，可在合并前客观拦截这类削弱验证的补丁。

## Acceptance Criteria

- [ ] 新增 src/molt/verifier_guard.py 提供 flag_verification_bypass(diff_text) -> list[str]，对删除既有测试断言行、修改 tests/ 下非 tests/auto/test_*.py 的测试文件、仅有测试改动而无 src 改动这三类 diff 分别返回对应标记，对干净 diff 返回空列表；由 python -m molt guard-diff --diff <文件> 调用，有标记退出码非 0、干净退出码 0。
- [ ] tests/auto/test_verifier_guard.py 覆盖上述三类标记、干净 diff 返回空以及 CLI 退出码两种场景，全部通过。

## Possible Change Points

- 新建 src/molt/verifier_guard.py（diff 解析与标记纯函数）
- src/molt/__main__.py 增加 guard-diff 子命令
