# ADR 0004：知识库信任分级、写入白名单与迁移策略

- 状态：已采纳（B-03，2026-12-24）
- 关联：`src/molt/ledger.py`（schema v3、`add_knowledge`、`recent_prompt_knowledge`）、`src/molt/artisan.py`、`src/molt/planner.py`、`src/molt/steward.py`、`src/molt/anchor.py`、`src/molt/api.py`、`web/src/components/KnowledgeView.tsx`

## 背景

原 `knowledge(id, kind, content, refs, created_at)` 为自由文本：`recent_knowledge(5)` 原样进入 artisan 提示词，planner 的 self snapshot 也会带出最近知识。任何来源（including 外部抓取动机、被污染摘要）都可能进入提示词，且无来源、无哈希、无过期控制。

## 决策

1. **信任级**（`KNOWLEDGE_TRUST_LEVELS`）：`operator` > `internal_verified` > `internal_telemetry` > `external_untrusted` > `quarantine`，另加 `legacy` 表示迁移前旧行。
   - 提示词可见级（`PROMPT_TRUST_LEVELS`）：仅 `operator` 与 `internal_verified`，且未过期。
2. **Schema v3**（迁移 003，幂等编号迁移）：`knowledge` 增列 `trust`、`source`、`sha256`、`expires_at`。
   - 新库默认 `trust=internal_verified, source=system`。
   - 旧库迁移时新增列默认 `legacy`；迁移回填 `source=legacy_migration`、计算 `sha256`，保留 `refs/created_at` 原值。
   - 旧行只留在控制面（看板/账本/审计可查），不再进入任何提示词。
3. **统一写入入口**：`Ledger.add_knowledge(content, kind, refs, *, trust=None, source="system", expires_at="")`
   - 来源白名单 `ALLOWED_KNOWLEDGE_SOURCES = operator/system/steward/anchor/artisan/planner/scout/recovery`；未知来源抛 `ValueError`。
   - trust 必须属于枚举且不可写 `legacy`；`source=operator` 默认 `trust=operator`，其余默认 `internal_verified`；可显式降级为 telemetry/untrusted/quarantine。
   - 内容清洗 `clean_knowledge_content`：去首尾空白、拒绝空串、拒绝超长（>1200 字符）、拒绝 URL（http/https/www）、拒绝凭据样式（`api_key=`/`token:`/`password:`/`secret=`/`Bearer xxx`/`sk-…`/`MOLT_LLM_`/`.env`）。
   - `expires_at` 可空（永不过期）或 ISO-8601（规范化为 UTC seconds），非法格式拒绝写入；过期判断 `is_knowledge_expired`（`<= now` 视为过期）。
   - 入库计算 `sha256` 供审计/一致性校验。
4. **提示词出口统一过滤**：新增 `Ledger.recent_prompt_knowledge(limit, now)`（`knowledge_prompt_safe`：trust ∈ operator/internal_verified 且未过期）。
   - `artisan.prepare_knowledge` 改用该方法（再做 memory_gate/版本重验/条数字符上限/去代码块）；
   - `planner.generate_requirements` 优先用 `recent_prompt_knowledge` 取历史经验；
   - `Ledger.self_snapshot()["recent_knowledge"]` 同样走 prompt-safe 视图（避免 snapshot 泄漏低信任内容）。
5. **写路径容错**：steward/anchor 写知识被拒时只记日志不抛致命异常（`_add_knowledge`/try-except），不因一条被拒知识中断验收/部署。
6. **控制面展示**：`api.list_knowledge` 返回 `trust/source/sha256/expires_at/prompt_safe`；`/knowledge` 页面显示信任徽标（ok/warn 区分 prompt_safe）、过期时间、来源、refs 与 sha256 短前缀；fixtures 重导出。

## 后果

- 迁移前 118 条旧知识全部标 `legacy`（提示词可见数 0），提示词不再包含未分级历史文本；新部署/验收知识自动以 `internal_verified` 入库并可注入。
- 旧提示词行为对比可复现：迁移测试构造旧库（v2，2 条旧行）→ 迁移后 `recent_prompt_knowledge`/`self_snapshot`/`prepare_knowledge` 均为空；新增 operator 行后两次读取一致（确定性回放）。
- 写入违规（URL/凭据/超长/非法 trust/未知 source）被逐条拒绝并单测覆盖；运维/闭环写入被拒只记日志。
- 兼容性：`add_knowledge` 旧调用签名保持可用（默认 source=system、trust=internal_verified）；fake ledger 无新方法时 `prepare_knowledge` 回退到 `recent_knowledge`。
- 迁移前已用 `VACUUM INTO` 备份 `state/backups/pre-b03-ledger.sqlite`；`verify_audit` 不受迁移影响（仍为 True）。
