# ADR 0007：LLM 轮次轨迹落账与展示边界

- 状态：已采纳（2026-12-29，1.3.0）
- 背景：控制台只能看到任务与事件的结果，看不到每次 LLM 调用的用途、token、耗时与失败原因，无法回答"这个任务跑了几轮、钱花在哪、为什么被拒"。借鉴 ARTEX 任务详情页的轮次轨迹体验。

## 决策
1. **落账本，不落日志文件**：新增 `llm_trace` 表（迁移 008，schema v8），字段含 role / task_id / purpose / model / tokens / elapsed_s / ok / error / in_chars / out_chars / preview_in / preview_out；保留上限 5000 条（`LLM_TRACE_RETENTION`），超限按最旧删除，不引入外部存储。
2. **埋点在 `llm.py` 客户端**：`LLMClient(role=…, trace=sink)`，调用处传 `purpose=`，任务级调用前 `bind(task_id=)`（artisan 候选/验收、steward review 已绑定；planner/dispatch 属周期流水）。sink 为短连接写入器（`ledger_trace_sink`），每次落账独立开关连接，不与角色进程的长连接 Ledger 冲突；埋点失败静默降级，绝不影响推理主链路。
3. **内容安全边界**：preview 截 400 字符并过 `secret_hygiene.redact_text`；trace 内容视为注入内容——控制台只转义渲染，任何路径不得将 trace 文本回流进 Steward/角色提示词或知识条目。
4. **接口**：`GET /api/v1/role/trace?name=&limit=&task=` 将 LLM 行与角色系统事件（task_created/deploy 等）按时间合并；`task=` 同时过滤 LLM 行与 `entity=task:<id>` 的审计行，并返回 `tasks` 分面（每任务调用数，最新 30 个）供筛选 chips；`GET /api/v1/tasks/{id}/trace` 复用同形状给任务弹框「执行过程」时间线。
5. **筛选状态放 URL**：角色详情 `?role=&tab=&task=` 全部经 `useUrlParams` 同步（可分享、刷新保持、返回清参），与 1.1.0 以来的"URL 即状态"约定一致。

## 后果
- 可观测性显著提升：token 消耗、失败重试、每任务轮次一目了然；概览卡显示角色当日 LLM 调用/消耗。
- 账本体量受控（≤5000 行 + 800 字符 preview 上限）；跨任务的全局分析需另建聚合，不在本期范围。
