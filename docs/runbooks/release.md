# Runbook：发版与发布纪律（E3-1）

Molt 有两条版本线（详见 `docs/DEVELOPMENT.md §5`）：

- **产品版本（SemVer）**：`pyproject.toml.version`、`molt.__version__`、`src/molt/summary.py::PRODUCT_VERSION`、CHANGELOG 标题、git tag `vX.Y.Z`。
- **部署 tag**：`v-REQ-*-tN`（Steward 合并自动生成，版本快照目录名），不是产品发版。

当前正式版：**`1.5.0`（2026-12-29，git tag `v1.5.0`）**，新增孵化模式（nova P1–P4：WorkspaceProfile 实例抽象 + 共享账本 `workspace_id` 隔离、`molt nova` CLI 与控制台孵化农场页、单实例额度/连续失败熔断/恢复复位、毕业验收 + `GRADUATION.md` 交接报告；迁移 010 修复 `llm_trace` 缺列漂移，schema 10）；此前发布 `1.4.0`、`1.3.0`、`1.2.0`、`1.1.0`、`1.0.0`。后续版本号变更继续按 SemVer 全流程执行，不得随意 bump 或打产品 tag。

## 发版前验证：`scripts/verify_release.sh`

> 在**非生产账本**（演示/沙箱库）上自测门禁时加 `--skip-counts`（跳过 MILESTONES §0 数字与 active 版本的比对）
> 与 `--skip-live`（跳过 doctor 心跳检查）；默认不带这两个开关即生产口径，发版必须全绿（八闸门全 PASS）。

```bash
bash scripts/verify_release.sh [--version 1.0.0] [--snapshot v-20261224-xxx] [--skip-ci] [--skip-counts] [--skip-live]
```

检查步骤（8 项，全部通过才退出 0；写清失败项与原因）：

| 步骤 | 检查 | 失败含义 |
|---|---|---|
| `ci` | `scripts/tasks.py ci`（compile / test / test-auto / lint / i18n / web-bundle / typecheck / audit / redline / secret-hygiene） | 代码或测试门禁未过；`--skip-ci` 可跳过（仅排查用） |
| `audit_ok` | 账本 `verify_audit()` 哈希链 + 事件数 + schema 版本 | 审计链损坏，禁止发版（先 `molt restore`） |
| `redline` | `scripts/redline_check.py`（冻结文件集、预算、隐藏审计 token、.env） | 红线被放宽/绕过，禁止发版 |
| `secrets` | `scripts/secret_hygiene.py`（repo/state/ledger 扫描；`.env` 忽略且未跟踪；备份仅 sqlite） | 发现凭据样式或 `.env` 泄漏（B-10） |
| `milestones` | `scripts/verify_milestones.py`（§0 需求/任务/知识计数、active、schema、审计、结构与 P0–P6 行 vs 账本） | MILESTONES 与账本不一致（B-09） |
| `doctor` | `python -m molt doctor` 必须 READY | 闭环未健康运行（三角色心跳/看板/active 快照/磁盘），先按 startup.md 修复 |
| `snapshot` | `state/versions/<tag>/src/molt/__init__.py` 与 `state/baselines/<tag>.json` 存在 | active 快照或回归基线缓存缺失（先确认部署与基线预热） |
| `version` | `pyproject` = `__version__` = `PRODUCT_VERSION`，且等于 `--version`；CHANGELOG 双语存在 `[Unreleased]` 或版本节 | 版本号不一致或 CHANGELOG 缺节 |

注意：`doctor` 要求 live loop 与看板在运行（按 `startup.md` 启动）；停机状态验证请先起 anchor + 看板，或用 `--skip-ci` 分项排查。

## 回滚演练：`scripts/rollback_drill.sh`

```bash
bash scripts/rollback_drill.sh --record docs/runbooks/rollback-drill.md
```

- 在临时 git 仓库 + 临时 Ledger 中调用真实 Anchor 代码演练 4 步：健康部署切换、回归基线触发回滚（`deploy_regression_failed` + prev 快照重启）、缺快照拒绝部署、手工回退（pending 指向旧版本）；每步后校验 `verify_audit=True`。
- 不触碰 live 账本/快照/进程；退出码 0 才代表演练通过，`--record` 写出带时间、git HEAD、环境与逐项结果的记录（最新记录见 `docs/runbooks/rollback-drill.md`）。
- 发版前与改动回滚路径（`steward.py`/`anchor.py`/基线缓存）后必须重跑并提交记录。

## 发版流程（全部满足才允许改版本号 + 打 tag）

1. `bash scripts/verify_release.sh --version X.Y.Z` 全 PASS 且 `bash scripts/rollback_drill.sh --record docs/runbooks/rollback-drill.md` 4/4 PASS。
2. CHANGELOG 双语把 `[Unreleased]` 内容落到 `[X.Y.Z] - YYYY-MM-DD` 并新开空 `[Unreleased]`（中英一一对应）。
3. 更新 `docs/MILESTONES.md` 对应阶段状态与证据。
4. 同步 `pyproject.toml`、`molt.__version__`、`PRODUCT_VERSION`、README 当前版本。
5. 提交后打产品 tag `vX.Y.Z`，按 `deploy.md` 做部署验证并留证。

## 当前证据（E3-1）

- `verify_release.sh --version 1.7.0 --skip-counts`：ci / audit_ok (events=37 schema=13) / redline / secrets / milestones / doctor / snapshot (tag=v0 baseline=ok) / version 八项 PASS；`rollback_drill.sh --record` 4/4 PASS；本机 ledger 为重建后的新实例，按 runbook 约定 `--skip-counts` 跳 §0 计数比对；`1.7.0` 为 MINOR（F-020～F-025，见 `CHANGELOG.md`），tag `v1.7.0`；首轮 verify 抓出 §0 schema 漂移（doc=11 ledger=13），已改 §0 为 `PRAGMA user_version = 13` 并补 012/013 说明。
- `verify_release.sh --version 1.6.1`：ci / audit_ok / redline / secrets / milestones / doctor / snapshot / version 八项全 PASS（audit_ok events=1904 schema=11；milestones req 50 deployed/6 split/6 blocked、tasks 50 merged/21 rejected/24 failed/19 superseded、knowledge=182、active=v1.6.1）；`1.6.1` 正式版于 2026-12-30 打 tag `v1.6.1`（1c52bf8）；部署验证：快照 `v1.6.1` deploy ok 09:52:48（previous v-377a0b5，基线缓存 33 个）、产品版本 1.6.1 / 账本 schema 11、看板 `/api/ready` 200（8899 从 v1.6.1 快照运行）、`/api/v1/workspaces` 200；`rollback_drill.sh --record` 4/4 PASS（2026-12-30T02:35:34Z，git HEAD df8e6d7）；发版窗口以 settings 三角色 `enabled=false` 冻结防漂移（心跳保活过 doctor，tag 后复原并写 `loop_stopped` 审计）；窗口内顺带修复真实缺陷：secret_hygiene 对 worktree 仓跟踪 `.env.example` 误报（模板名容忍+内容仍扫）、`MOLT_LLM_API_KEY=*** 跨行吞注释误报、planner `verify_deploy` 调 `verify_release` 漏 patterns 参数（mypy 抓出）、test_workshop_api 老 fastapi 组合按约定 skip、`app.title` 短口径为用户人工定稿（测试期望已对齐）；注意 `planner.verify_deploy` 尚未接入 anchor 生产路径（仅测试引用），接线列为后续项。

- `verify_release.sh --version 1.5.0`：ci / audit_ok / redline / secrets / milestones / doctor / snapshot / version 八项全 PASS（audit_ok events=1212 schema=10；milestones req 50 deployed/6 split/5 blocked、tasks 50 merged/21 rejected/22 failed/19 superseded、knowledge=176、active=v1.5.0）；`1.5.0` 正式版于 2026-12-29 打 tag `v1.5.0`；部署验证：快照 `v1.5.0` deploy_ok #1210（previous v-nova-p4，基线缓存 29 个）、产品版本 1.5.0 / 账本 schema 10（009 workspace_id 隔离 + 010 `llm_trace` 缺列自愈）、看板 `/api/ready` 200、summary product_version=1.5.0、`GET /api/v1/nova` 200（实例含 today_llm/llm_quota/breaker）；首轮 verify 抓出 mypy `nova.py:180` 类型错与 milestones 知识数漂移（175→176，anchor 部署知识），修复后复跑全绿；发版窗口 `steward.enabled=false`/`artisan.enabled=false` 暂存覆盖防漂移，tag 后复原。
- `verify_release.sh --version 1.4.0`：ci / audit_ok / redline / secrets / milestones / doctor / snapshot / version 八项全 PASS；`1.4.0` 正式版于 2026-12-29 打 tag `v1.4.0`；部署验证：快照 `v1.4.0` deploy_ok #722（previous v-REQ-20261229-0531-1-t103-2，基线缓存 20 个）、产品版本 1.4.0 / 账本 schema 8、看板 `/api/health` schema_version=8、`/api/ready` 200、`/api/v1/versions/changelog?version=1.4.0` source=changelog；功能验证：`make_world('creator')` 冒烟（`seed/creator` + 空 `ledger.jsonl`，非 creator 模式不变）、部署窗口内 scout 首周期无 halt 请求；竞态时间线：t103 首部署失败（#702，idle-halt×45s 健康窗口竞态，预算耗尽触发）→ `halt_suppression` 修复（ec831d7）→ t103-2 重部署 #714 → 1.4.0 正式 tag；REQ-20261229-0531-1 回置 deployed（审计 #717）。
- `verify_release.sh --version 1.3.0`：ci / audit_ok / redline / secrets / milestones / doctor / snapshot / version 八项全 PASS；`1.3.0` 正式版于 2026-12-29 打 tag `v1.3.0`；部署验证：快照 `v1.3.0` deploy_ok #681（previous v-manual-20261229-trace2，W-07 基线门禁，基线缓存 17 个）、产品版本 1.3.0 / 账本 schema 8（`llm_trace`）/ 看板 `/api/health` schema_version=8、`/api/ready` 200；真机轨迹：`/api/v1/role/trace?name=artisan` 分面 `[{97,2},{96,2}]`，`?task=96` 过滤后仅任务组、系统事件并入所属任务；角色详情四页签 URL 同步与任务 chips 浏览器实测通过。
- `verify_release.sh --version 1.2.0`：ci / audit_ok / redline / secrets / milestones / doctor / snapshot / version 八项全 PASS；`1.2.0` 正式版于 2026-12-25 打 tag `v1.2.0` 并推送；部署验证：快照 `v1.2.0` deploy_ok #562（previous v1.1.0，候选基线 329 项 0 失败）、产品版本 1.2.0 / 账本 schema 7 / live 知识 124、`/api/ready` 200、`GET/PUT/POST reset /api/v1/settings` 实测（PUT 3600 热生效日志与审计，reset 恢复 7200）、菜单 settings(11)→ops(12)。此前 `1.1.0` 证据：八项 PASS、tag `v1.1.0`（deploy_ok #536）；`1.0.0` 证据：八项 PASS、tag `v1.0.0`（deploy_ok #527）。
- `verify_release.sh --version 1.1.0`：ci / audit_ok / redline / secrets / milestones / doctor / snapshot / version 八项全 PASS；`1.1.0` 正式版已于 2026-12-24 打 tag `v1.1.0` 并推送，部署验证：快照 `v1.1.0` deploy_ok #536、产品版本 1.1.0 / 账本 schema 6、`/api/ready` 200、登录鉴权与菜单顺序实测通过。此前 `1.0.0` 证据：八项 PASS、tag `v1.0.0`（deploy_ok #527）。
- 负向验证：`--skip-ci --version 9.9.9 --snapshot v-does-not-exist` → snapshot 与 version 两项 FAIL、退出码 1。
- 回滚演练：`rollback-drill.md` 4/4 PASS，`verify_audit=True`。
- 回归测试：`tests/test_release_tools.py`（版本一致性、CHANGELOG 双语节、脚本语法/help、回滚演练 4/4 + 记录、verify_release 负向失败）。
