# ADR 0002：冻结内核 + 闭环可写白名单 + 需求卡拆卡策略

- 状态：已采纳（E0/E4 执行以来）
- 关联：`src/molt/sandbox.py`、`src/molt/planner.py`（`validate_draft`/`_path_rule_reasons`）、`src/molt/steward.py`

## 背景

Molt 让闭环自己改代码（Artisan 在 worktree 产出候选，Steward 验收后合并部署）。若闭环可改监督器/账本/沙箱本身，一次坏补丁即可破坏审计与回滚能力。

## 决策

1. 冻结内核（`FROZEN_FILES`）：`ledger.py`、`steward.py`、`artisan.py`、`anchor.py`、`config.py`、`llm.py`、`sandbox.py`。闭环候选改动命中即 `RuleError`。
2. 闭环可写白名单：仅允许修改 `src/molt/{scout,planner,world,__main__}.py`，新建 `src/molt/[a-z_][a-z0-9_]*.py` 或 `tests/auto/test_*.py`；其他目录（`evaluation/`、`docs/`、`scripts/` 等）不可写，需求卡验收也不得依赖它们。
3. 规模红线：单卡最多 2 改动点、2 条验收、≤150 行、只新增 1 个测试文件；过大由 Steward 自动拆卡或开发者拆卡。内核级改动（W-01…W-07、B-03/B-04 等）由开发者轨道直接提交并补单测，不进可写白名单卡。
4. 新模块必须有真实入口调用方断言（防止孤儿函数）：`prompt_budget` 被 planner/artisan 调用，`injection_scan` 被 planner 调用，`regression` 被 steward/anchor 调用。
5. 路径/符号存在性校验（B-02）：planner 拒收点名不存在路径或未定义符号的草稿并写 `LAST_REJECTED`；卡里点名的接线点必须是真实入口（如 steward.review_task/anchor.handle_pending）。
6. 大卡拆小：拆成「纯模块卡」+「接线卡」，顺序执行（如 REQ-20261224-0645-2 → 0713-1/0713-2）。拆卡用开发者脚本更新账本（`requirement_split` / `requirement_split_child` / 父卡 `split`）。

## 后果

- 闭环可安全自进化：B-01 注入扫描/事件、B-02 实体校验、0234-1 regression 模块均由闭环自交付并部署。
- 需要拆卡与偶尔的开发者补丁（如 loop 产测试的 ruff E402/F401、mypy 类型）；`verify_audit` 与 `redline_check.py` 保证红线未被绕过。
