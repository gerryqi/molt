# REQ-20261223-1000-1: 需求草稿去重函数 dedupe_drafts

- id: REQ-20261223-1000-1
- source: manual
- node: F-002
- created_at: 2026-12-23T10:00:00Z
- priority: high
- status: proposed

## Motivation

Scout 每次从同一来源可能产出主题重复的需求草稿。先实现一个纯函数按归一化后的标题去掉重复草稿并保持顺序，为后续需求入库前的去重做准备。

## Acceptance Criteria

- [ ] 在 src/molt/planner.py 中新增函数 dedupe_drafts(items: list[dict]) -> list[dict]：按 title 归一化（strip、小写、连续空白折叠为一个空格）去重，只保留首次出现的条目并保持原有顺序；空列表返回空列表
- [ ] 在 tests/auto/ 下新增 unittest 测试覆盖：重复 title（大小写/空白不同）只保留第一条、空列表、无重复时顺序不变

## Possible Change Points

- src/molt/planner.py 新增 dedupe_drafts
- tests/auto/test_dedupe_drafts.py
