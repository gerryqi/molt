# REQ-20261229-0232-4: 新增 arXiv RSS 新论文列表源并入 collect_world

- id: REQ-20261229-0232-4
- source: manual
- node: F-002
- created_at: 2026-12-29T02:32:47Z
- priority: medium
- status: deployed
- 规模红线: 规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py；超过就先拆小
- 路径红线: 可写路径白名单：只能修改 src/molt/scout.py、src/molt/planner.py、src/molt/world.py、src/molt/__main__.py；只能新建 src/molt/*.py 或 tests/auto/test_*.py；其他路径（如 evaluation/、docs/、scripts/、configs/ 等）不允许写入，需求、工单与测试也不得依赖这些路径。

## Motivation

现状：供给完全依赖 search API（耗配额）+ GitHub releases（月频，恒 0 新增）。arXiv 提供 cs 分类的 RSS listings，不占搜索配额，每天稳定给出全量新论文，能把『无米下锅』变成『有米可筛』。

## Acceptance Criteria

- [ ] src/molt/world.py 新增 fetch_arxiv_rss(timeout=25, log=None)：请求 https://rss.arxiv.org/rss/cs.AI 并用现有 ATOM/RSS 解析习惯产出与 fetch_arxiv 相同结构的条目（external_id 用 arxiv:<base-id> 归一、source 为 arxiv、summary 截 1200 字符）；任何异常时记 WORLD_SOURCE_STATS errors 并返回空列表，不抛出。
- [ ] collect_world 在 arxiv 启用时于 fetch_arxiv 之后追加合并 fetch_arxiv_rss 结果并按 external_id 去重；新增 tests/auto 测试 patch molt.world._get 注入一段假 RSS，断言条目字段齐全、与 search 结果去重、异常时不影响其余来源。

## Possible Change Points

- src/molt/world.py：新增 fetch_arxiv_rss + collect_world 合并调用
