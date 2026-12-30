# ADR 0005：提案状态机、三层经验、预算语义、评测前缀排除与密钥卫生（B-05…B-10）

- 状态：已采纳（P3 收尾，2026-12-24）
- 关联：`src/molt/revision_proposer.py`、`src/molt/experience.py`、`src/molt/budget.py`、`src/molt/internal_tasks.py`、`src/molt/secret_hygiene.py`、`src/molt/ledger.py`（schema v5）、`scripts/verify_milestones.py`、`scripts/secret_hygiene.py`、`steward.py`/`anchor.py`/`planner.py`/`scout.py`/`world.py`/`artisan.py`/`summary.py`/`api.py`、`web/src/components/{Overview,KnowledgeView}.tsx`

## 决策摘要

1. **B-05 提案状态机**（`revision_proposer.ProposalStateMachine`）
   - 表 `proposals(id, key, status, generation, active, payload_json, created_at, updated_at)` + 部分唯一索引 `idx_proposals_single_flight`（`proposed/evaluating/evaluated_pass` 同 key 仅 1 条 → DB 级 single-flight）。
   - 状态机：`proposed → evaluating → evaluated_pass → promoted → rolled_back`，另有 `evaluated_fail/rejected`；非法边与 expected 不匹配的 CAS 更新返回 False。
   - `try_begin`：单飞行 → 冷却（同一 key 最近非 rolled_back 行在 `cooldown_seconds` 内拒绝）→ `max_generation` 上限（默认 3，按非 rolled_back 行最大代计）；并发插入撞唯一索引/锁冲突重试后统一返回 `single_flight`。
   - `promote` 保证同 key 只有一个 `active=1`；`rollback` 只允许回滚当前 active 的 promoted 行；rolled_back 行不计入 generation（回滚后不消耗代）。
   - 接线：`steward.split_requirement` 先 `try_begin("split:<req>")` → `evaluating`，拆完写 payload.children 并 `evaluated_pass`；`anchor` 部署成功 `promote_for_requirement(pending_req)` 提升为 promoted；部署失败/缺快照 `reject_for_requirement` 关闭；拒绝记 `proposal_refused` 审计并返回空。
2. **B-06 三层经验**（`experience.py`）
   - `episode`（单次失败轨迹）永不进提示词（`ledger.knowledge_prompt_safe` 与 `memory_gate.filter_injectable` 双重排除）；
   - `lesson` 需 ≥2 个独立 evidence id 或 operator 来源（`record_lesson` 不足即拒收）；同一 key 的 episode 累积到 2 条独立证据自动升级 lesson（operator 单条即升级）；
   - `workflow` 需 ≥4 条独立证据（lesson 自动升级或 `record_workflow`）；共享 key 的冲突内容写入 `knowledge_conflicts`（open 队列），`resolve_conflicts` 按层/新旧裁决并审计；`annotate_rows` 输出 `layer/decay_state/evidence_count/prompt_safe/conflict_open` 供 `/api/v1/knowledge` 与看板徽标展示；
   - 衰减/过期：`expires_at` 或 TTL（lesson 30 天 / workflow 90 天）过期后不再注入，>50% TTL 标 `stale` 仍可注入但看板提示；`promote_pending` 在 steward tick 自动扫描。
   - 接线：steward 拒绝/阻塞路径写 episode（不再直接写单证据 lesson）；`_add_knowledge` 跳过内部评测前缀。
3. **B-07 预算语义化 + 源预算**
   - `LlmBudget`：`consume(n)/reserve(n)` 硬上限；`exhausted`/`end_reason="exhausted"`/`snapshot()`（calls/max/remaining/state_file）；按 UTC 日文件持久化，重启恢复已花费；
   - 日志/审计区分：planner/artisan `budget_exhausted` 事件带 `end_reason`、`failure_class=budget_exhausted` 与预算快照；artisan 预算耗尽不增加 attempts，任务放回队列并写 `result_summary="budget_exhausted: waiting for LLM budget (resumable)"`（可续跑）；scout 以预算调用数增量判定 `llm_called` 并把 `budget` 快照写入 `cycle_done`；
   - `SourceBudget`：按日 `source_budget_<date>.json` 持久化源级请求配额（arxiv 10 / github 30）与 429 冷却；`world.fetch_arxiv/fetch_github` 请求前检查/计数，429 记录冷却；`/api/v1/summary.budget.sources` 与 Overview「预算与失败归因」卡展示；`summary.budget.failure_classes` 区分失败归因。
4. **B-08 评测任务前缀与递归排除**（`internal_tasks.py`）
   - 保留前缀 `rsi-eval-`、`evolution-eval-`；`is_internal` 支持 `v-/req:/task:/proposal:/version:` 前缀剥离；
   - Scout `fresh` 过滤内部条目、planner 拒绝内部 draft（`internal_prefix`）、steward `pick_next_requirement`/building tick/done 任务跳过（done 置 cancelled 并审计 `internal_task_skipped`）、steward/anchor/experience 写知识跳过内部 refs；回放/评测不会产生新提案。
5. **B-09 MILESTONES 校验**（`scripts/verify_milestones.py`）
   - 校验 §0–§5 结构、P0–P6 行，以及 §0 中需求/任务/知识计数、active version、`PRAGMA user_version`、`verify_audit = True` 与账本一致；接入 `scripts/verify_release.sh` 为 `milestones` 步骤，CLI 退出码可脚本比对。
6. **B-10 密钥卫生**（`secret_hygiene.py` + `scripts/secret_hygiene.py`）
   - 模式覆盖 `sk-…`/`ghp_…`/`github_pat_…`/`AKIA…`/`Authorization: Bearer …`/`api_key=` 等；`Ledger.audit` 写入前统一 `redact_text`，确保审计/账本不落密钥；扫描 repo 生产路径（`src/ scripts/ requirements/`，跳过 tests）、state 目录（`.env` 文件、versions 快照内 `.env`、backups 非 sqlite 载荷）、账本自由文本列；检查 `.gitignore` 忽略 `.env` 且未被 git 跟踪。
   - CLI 接入 `scripts/tasks.py ci`（第 10 门 `secret-hygiene`）与 `verify_release.sh` 的 `secrets` 步骤。
7. **Scout 巡查间隔**：默认 `interval_seconds=7200`（2 小时），支持 `.env` 的 `MOLT_SCOUT_INTERVAL_SECONDS` 覆盖；CLI `--interval` 默认取设置值；空闲退避不再缩短到低于基准间隔（2h 基准保持 2h）。

## 后果

- 冻结内核新增 `proposals`/`knowledge_conflicts` 表（schema v5，迁移 004/005 幂等；旧库升级保留数据）。
- 失败归因与预算恢复可观测：看板总览区分 LLM/源预算与 failure_class；知识页展示衰减/冲突徽标。
- 内部评测任务不再递归回流；发布前校验覆盖账本数字、结构、密钥卫生与回归/回滚演练。
