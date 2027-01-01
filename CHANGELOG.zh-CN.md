# 更新日志

本文件记录 Molt 的所有重要变化。格式遵循
[Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循
[语义化版本](https://semver.org/lang/zh-CN/)。
英文版：[CHANGELOG.md](CHANGELOG.md)

## [未发布]

## [1.7.0] - 2027-01-01

### 新增
- 新增失败分类 `gate_rejected`：来自确定性门禁（diff 守卫、证明门、Web 门、第二意见、验收路径预检）的拒绝不再混入 `review_rejected`。
- 任务详情新增「门禁证据」：列出该任务的证明门 / Web 门 / 第二意见记录；概览新增 7 天内各门禁的通过/拒绝计数。
- 自演化循环现在可以改控制台（组件、lib、页面路由、i18n 字典），但必须过静态门（i18n 对齐/禁止 CJK 字面量/新测试形状）、
  可选 node 门（lint、typecheck、vitest、next build、首屏预算）以及新增 web 测试的基线失败证明；控制台配置、登录页面、
  既有测试与 e2e 保持冻结，合并后把构建产物发布到 web/out。
- 行为证明门：循环新增的自动测试必须在基线提交上失败，才算这次改动的证据；基线已通过的新测试
  视为无效证据并拒收，git/环境异常则跳过该门而不阻塞合并。
- 独立第二意见复审：第一审通过后再由独立复审者（安全/正确性 + 可维护性）交叉检查；复审不可用或
  预算不足时不会阻塞合并。
- 重复失败派单提示：同一失败类型一周内重复出现时，下一张工单的简报会带上该类的固定对策说明
  （只是提示，不构成门禁）。
- 新增 arXiv RSS 新论文列表源 `fetch_arxiv_rss`：请求 `https://rss.arxiv.org/rss/cs.AI`，不消耗
  搜索 API 配额，`external_id` 归一为 `arxiv:<base-id>`，摘要截断 1200 字符，异常记入来源错误且
  不抛出；arXiv 启用时并入 `collect_world` 并按 external_id 去重。
- 跨批标题查重排除 `deployed` 与 `rejected` 需求（并限定当前工作区），已完成功能不再拦截相似
  新草稿，在途 proposed/building 标题仍会被过滤。
- `__main__.check_gate` 惰性包装：保持既有自动闸门测试可 patch，同时维持导入
  `__main__` 不提前加载 planner 的工作区档案惰性约束。
- `install.sh` 一键本地安装脚本（自动检测 Python >= 3.11、创建虚拟环境、安装 Molt 与 dashboard
  依赖、支持 `--dev`/`--web` 选项、准备 `.env` 并打印后续步骤）；README 增加安装章节。
- 已毕业的孵化项目可重新孵化（工坊列表中已毕业项目的按钮变为「重新孵化」→ `workshop.start`
  → `nova.reopen`，清除停止标记与心跳并记录 `nova_reopened` 审计），可继续通过人工投料注入灵感
  进行新一轮孵化。

### 修复
- Artisan 提交信息改为英文 ASCII 摘要（`artisan: REQ-... task N - update <文件路径>`），即使需求标题为中文也不写入提交信息，保证私库/公开库 git 历史为英文。
- Scout 队列深度、驳回率与待办计数按当前工作区过滤，归档/孵化工作区不再干扰宿主空转停机判断与队列节流。
- intrinsic 遥测需求草稿入队前执行与 LLM 草稿相同的规模/路径/符号校验；过大的复盘卡或指向
  docs/ 等不可写路径的卡片会被过滤，并通过 `intrinsic.LAST_FILTERED` 暴露过滤原因。
- 孵化全流程修复：nova planner 允许需求卡声明新的 `src/<pkg>/` 模块与函数（按档案模式校验，
  不再拿宿主符号检查）；人工投料在被标记已见前保留在队列中（被拒轮次不会吞掉投料）；nova 档案的
  自动化测试目录改为 `tests/`、允许编辑/新建匹配档案模式的源码路径，工匠提示词支持源码+测试两个
  新文件并在无固定可编辑列表时回退到项目现有源码；反作弊 diff 守卫按档案自动测试目录识别；
  孵化实例跳过宿主锚的回归基线守卫且基线文件按工作区命名；种子/功能树迁移容忍缺失旧表的数据库。
- 工坊暂停孵化实例即时生效（判活要求状态为 incubating；暂停会清空该实例心跳/活动，监工心跳线程
  与休眠循环在暂停标记/状态变更时停止；再次启动不会在上一个监工收尾时重复拉起）。
- 实例种子：未写头部字段的种子按 `mode=nova`、`workspace=<实例id>` 展示与记录；历史重复种子版本
  已按工作区去重并重新编号；种子版本表新增工作区列。
- 工作区种子页的人工投料现在投递到该工作区自己的投料箱（审计事件归属该工作区）；世界源页的最近
  巡查记录、已见计数与 arXiv 游标按工作区隔离。
- 事件列表的 actor 计数按工作区统计；工坊启动/暂停/编辑/删除/拉起监工、世界源保存、人工投料、
  种子评审与 nova 状态变更等审计事件均归属目标工作区。
- 工作区详情各 Tab 真正按工作区隔离：需求/任务状态筛选计数与知识类型计数不再显示宿主总数；
  种子版本按工作区记录与展示（seeds 表迁移为 `(workspace_id, version)` 复合主键）；功能树缓存
  按工作区隔离（同步实例不再清空宿主缓存）；实例的「版本」Tab 改为展示项目 Git 提交/标签历史。
- 在实例工作区里编辑种子，其种子版本、需求卡、任务与审计事件都写入该工作区而非宿主。
- 宿主/孵化互斥：人工暂停与互斥暂停在锚中改为"粘性"（不再因待办或世界探测自动恢复），待办按工作区
  计数，锚在暂停状态启动时不再拉起角色——工坊里暂停宿主后自进化真正停住，可安全运行孵化。
- 孵化心跳：`molt nova run/supervise` 现在在角色模块冻结档案之前设置 `MOLT_WORKSPACE`
  （`__main__` 延迟导入 planner + 调整 nova 初始化顺序），监工用 5s 心跳线程贯穿周期与休眠，
  心跳/活动键跟随实时工作区；监工遇到冻结档案不一致时直接拒绝启动。
- 孵化监工不再把 `molt_halted`（宿主暂停/互斥）当成休眠理由。
- 工坊对 `incubating` 实例的再次启动同样执行互斥（必要时暂停宿主）。
- 保存世界源会同时失效该工作区的世界缓存，新源下一轮抓取即生效。
- 工坊生命周期修正：`DELETE /api/v1/workspaces/{id}` 现在也能归档孵化中的实例（同时停止其监工），
  已归档工作区不再残留在工坊列表中；孵化总闸 `nova.enabled` 在工坊启动、监工拉起与孵化循环中
  一致生效（工坊页面同步提示），设置开关与工坊控制不再互相矛盾。
- 控制台：工坊「新建孵化」与「编辑」统一为同一个模态弹框，不再显示在页面底部。

### 新增
- 世界源可编辑：按工作区编辑 GitHub 关注仓库 / arXiv 检索式（`PATCH /api/v1/sources`，
  持久化到 `state/world_sources.json` 并审计），Scout 下一轮抓取热生效。

## [1.6.1] - 2026-12-30

### 修复
- **孵化工作区隔离**（`molt nova` 监工）：孵化周期现在尊重 `scout.enabled / steward.enabled / artisan.enabled`
  运行时开关——"暂停角色"不再被实例监工以进程内调用绕过；被关阶段在 pass summary 记 `skipped_by_switch`。
- `experience.promote_pending` / `_key_filter` 按 `workspace_id` 过滤知识扫描：实例 steward 不再把本体 episode
  提升为 lesson（反向同理）。
- Scout 空闲跟踪 meta 键（`scout_idle_streak`、`scout_last_fresh_ts`）非 self 工作区加 `.<ws>` 后缀命名空间
  （self 保留裸键）；角色详情 API 按 workspace 读取。
- 回归守卫：结构化 runner 取代 `-v` 文本解析（修缺键误报）、fork 点过滤、测试输出裁剪只认锚定失败行。
- 合并流：base 前移导致 ff-only 失败时回退常规合并（冲突则 abort）。
- 预算语义：`0` 恢复为"不限制"（此前被当成 0 次可用），前端显示 ∞。
- steward 不再对已存在 lesson 每 2 秒重复回报 promoted；steward 三类 LLM 调用全部计入日预算
  （`llm.daily_budget`，默认 120）。

### 新增
- **失败模式前置闸门族**：`guard.py` 失败模式规则库、`review_gate` / `failure_review` 聚类模块、planner
  `pre_gate_check` 接入任务分发（`__main__.py`）、world `failure_class` 统计与知识条目、部署失败检查单与
  版本锚点健康窗口前置检查、`verify_release` 前置检查函数并入 planner 流程。
- **Scout 24h 连续供给**：队列水位 tick 循环、空闲自动停机默认关闭、scout 预算预留、去重与驳回率降频、
  watchdog 接线；introspect 冷却改为运行时设置（默认 1h），内禀聚类纳入 rejected，停滞阈值 48h→24h。
- 知识条目陈旧度标记（防止有害条目沉默留存）；种子与功能树按 1.6.x 现状刷新（F-011…F-019），
  F-008 造物主模式正式否决并入 nova 孵化路径。

### 性能
- artisan 提示词按相关性装配（输入 token -64%）+ token 日预算；提示词裁剪 P1+P2、dispatch 确定性、
  repair 短上下文、budget summary 增加 `by_purpose` 记账。

### 测试
- 主套 321 / auto 328（含 6 项工作区隔离契约测试）；`verify_release` 八闸门与回滚演练已为 1.6.1 留证。

## [1.6.0] - 2026-12-29

### 新增
- **工坊控制台**：一个列表管理所有进化实例——宿主（self）与孵化项目——含类型/状态徽章、心跳、今日 LLM、
  最近事件与启停/编辑/删除。取代旧 `/nova` 页（该页现在跳转到 `/workshop`）；13 个平铺菜单收为 4 个：
  **工坊 · 事件 · 设置 · 运行状态**（退役的菜单键在升级时自动禁用）。
- `workshop.py` 生命周期模块：`list_workspaces` / `start` / `pause` / `update` / `delete`（软删=归档）/
  `detail`（按 workspace 的 seed/sources/roles/features/versions 数据）/ `budget` / `scoped_settings`。
- **互斥 + 并行上限**：启动宿主会暂停所有孵化实例，启动孵化实例会暂停宿主（两个方向都写 audit）；
  孵化实例之间可并行，上限 `workshop.max_incubating`（默认 2）。新建孵化默认 `paused`，不会静默抢槽。
- 新 REST：`GET /api/v1/workspaces`、`GET /api/v1/workspaces/{id}/detail`、
  `POST /api/v1/workspaces/{id}/start|pause`、`PATCH /api/v1/workspaces/{id}`、`DELETE /api/v1/workspaces/{id}`。
- 详情页 `/w?id=<ws>&tab=<tab>`，10 个 tabs（总览/种子/世界源/角色/需求/功能树/知识/任务/版本/事件），
  数据类 tab 全部按 `workspace=` 过滤。
- `GET /api/v1/requirements|tasks|knowledge|events` 支持 `workspace=`；`GET/POST /api/v1/seed` 支持
  `workspace=`（各写各的 SEED.md）。
- 实例级 `llm_quota`（注册表覆盖）与共享池均分：多个孵化并行时取 `min(自身配额, 全局日池 ÷ 运行数)`。

### 变更
- 权限：宿主循环控制（`/api/v1/control`）与宿主回滚（`/api/v1/versions/rollback`）收紧为 **admin only**；
  工坊启停/编辑 = operator；删除/归档 = admin。
- 旧 9 条一级路由（`/`、`/seed`、`/sources`、`/roles`、`/requirements`、`/features`、`/knowledge`、
  `/tasks`、`/versions`）跳转到 `/w?id=self&tab=…`；`/` 跳转 `/workshop`。
- `nova.instances()` 增加 `nova` supervisor 心跳。

### 测试
- `tests/test_workshop.py`（列表/互斥/上限/CRUD/detail/预算/配额）、`tests/test_workshop_api.py`
  （viewer/operator/admin 权限矩阵），全量 279 项。

## [1.5.0] - 2026-12-29

### 新增
- 孵化模式（nova，P1–P4）：`WorkspaceProfile` 抽象（`workspace.py` + `state/workspaces.json` 注册表 +
  `MOLT_WORKSPACE` 进程选择）把流水线各环节（沙箱/规划师/侦察/管家/工匠/自省）从「宿主=Molt」硬编码改为
  按实例画像取数；共享账本 requirements/tasks/knowledge/seen/llm_trace 增加 `workspace_id` 列（迁移 009–010），
  N 个项目在一条控制面、一条审计链上并行进化。
- `molt nova seed|list|run|supervise|graduate|archive|resume|stop` 命令行与控制台孵化农场页（`/nova`）：
  播种校验种子卡、在 `D:/AI/nova/<slug>` 建独立 git 仓 + 脚手架并注册 profile；页面按实例展示需求进展、
  在途工单、HEAD、心跳与今日 LLM 用量，动作分级（列表登录即可，播种/停止/投料/恢复 operator+，毕业/归档仅 admin）。
- 孵化治理：`nova.enabled` 总闸（默认关）、单实例日 LLM 额度（`nova.daily_llm_calls_per_instance`）与
  连续失败熔断（`nova.max_consecutive_failures`）——触发即自动暂停并在控制台显示熔断徽章与原因，
  resume 复位失败连击后可继续孵化；毕业流程跑实例验收套件、生成 `GRADUATION.md` 交接报告、打附注 tag
  并将实例脱离闭环。
- 内禀信号（blocked 停滞、失败聚类、LLM 错误聚类）按 workspace 隔离，nova 需求卡使用 `REQN-` 前缀，
  实例自矿互不串扰。

### 修复
- 迁移漂移（schema 10）：在 009 迁移补上 `llm_trace` 条目之前就打上 `user_version=9` 标记的库永远缺该表的
  `workspace_id` 列——实例轨迹写入静默失败、控制台 `/api/v1/nova` 报 500。迁移 010 幂等修复此类库。
- P2 加列后 `llm_trace` 插入占位符数量未跟上（13→14）导致轨迹全量报错；nova 脚手架 bootstrap 的
  `describe()` 导入路径错位导致毕业验收必挂。

## [1.4.0] - 2026-12-29

### 新增
- 自省需求卡：世界巡查持续空转且账本无待办时，scout 从功能树 seed 节点中"未被后续需求引用"的节点生成候选需求卡（每节点冷却、每日上限、审计留痕，草拟 LLM 轨迹单独记 purpose），供给断供不再让进化闭环停摆。
- 造物主模式最小闭环（F-008）：`world.py` 新增 `World` 容器与 `make_world(mode, seed_dir)` 工厂；`creator` 模式输出隔离到 `seed_dir/creator` 并自动创建空 `ledger.jsonl`，其余模式行为不变。

### 变更
- 整理闭环合并代码（`introspect.py` 与自动测试未用导入清理），lint 门禁在合并代码上恢复全绿。

### 修复
- idle-halt 与部署窗口竞态：存在待部署快照或进程启动 90 秒内不再请求 halt（`scout.halt_suppression`，新增 3 条单测）。该竞态是 `v-REQ-20261229-0531-1-t103` 首次部署失败的根因（预算耗尽的世界 + 空账本 ⇒ 重启后首周期即 halt ⇒ 健康检查超时回滚）。
- 需求 `REQ-20261229-0531-1` 因首次部署失败滞留 `blocked`，重新部署 `v-REQ-20261229-0531-1-t103-2` 成功（deploy_ok #714）后已回置 `deployed` 并留审计事件。

## [1.3.0] - 2026-12-29

### 新增
- LLM 轮次轨迹落账（schema v8 新增 `llm_trace` 表）：每次模型调用记录角色、任务、用途、模型、token、耗时、
  成败与脱敏输入/输出预览（截 400 字符、过 secret_hygiene，保留上限 5000 条）。埋点在 `llm.py`
  （`role=`/`trace=`/`bind(task_id=)`/`purpose=`），scout、steward、artisan、planner 与控制台对话全部接入。
- ARTEX 风格角色详情页：吸顶头部 + 统计卡（心跳、活动阶段、重启次数、任务数；侦察另有连续空转计数），
  页签「概览 / 轨迹 / 工作项 / 日志」与 URL 同步。轨迹页签按任务分组展示轮次（LLM 调用 + 关联审计事件），
  带 token/耗时/成败标记与可展开预览，并提供任务筛选 chips（`?task=` 保留在 URL 可分享）；日志页签读取
  `state/logs/<role>.log` 尾部（256 KB）。
- 任务详情「执行过程」时间线：单任务的 LLM 轮次与审计事件合并展示。
- 控制台接口：`GET /api/v1/role`、`/api/v1/role/log`、`/api/v1/role/trace`（支持 `task=`）、
  `/api/v1/tasks/{id}/trace`，以及 `tasks?role=` 过滤。
- 版本页点击版本名弹出更新日志弹框：正文取自 `CHANGELOG.zh-CN.md`，无条目的部署 tag 回退账本部署事件。
- 世界发现链路优化（自进化任务落地）：侦察拒稿原因逐条落账本与日志；被拒条目改为有界重检而非一次性拉黑；
  `fetch_arxiv` 查询轮转以对齐每日配额；单验收标准草稿自动补足测试项而非整卡丢弃；并新增 8 张世界发现
  优化需求卡（可观测性、条目重检、供给源、漏斗修复）。

### 变更
- steward 验收与 artisan 候选调用绑定任务 id，轨迹按所属任务分组；轨迹页签中任务级系统事件并入对应任务分组。

### 修复
- LLM 网关兼容：HTTP 400 时剥离网关不支持的参数（如 auto 路由拒绝的 `temperature`）并自动重试一次。
- `useUrlParams` 多实例经全局事件同步，修复角色行点击后页面不跳转的问题。

## [1.2.0] - 2026-12-24

### 新增
- 系统设置页面与菜单入口（`系统设置 / System Settings`，位于运行状态之前）：新增接口
  `GET/PUT /api/v1/settings` 与 `POST /api/v1/settings/reset`；登录用户可查看，仅管理员可修改/恢复默认，
  带范围校验与审计事件（`settings_updated`、`settings_reset`）。
- Scout 调度设置存入账本（schema v7 新增 `settings` 表）：`scout.interval_seconds`（60–86400，默认 7200，
  预置 15 分钟/30 分钟/1 小时/2 小时/6 小时/12 小时/24 小时）与 `scout.idle_halt_seconds`（3600–604800，默认 86400）；
  优先级：控制台覆盖 > 环境变量/.env > 默认值。
- 功能开关：`scout.enabled`、`sources.arxiv.enabled`、`sources.github.enabled`、`steward.enabled`、
  `artisan.enabled`、`experience.enabled`、`injection_scan.enabled`、`seed_auto_review.enabled`、
  `chat_llm.enabled`。安全门禁（审计链、verify_release、redline、secret hygiene、W-07 回归守卫、冻结内核）
  按设计不提供开关。
- 热生效：Scout 在分片休眠检查点重读轮询间隔与开关（无需重启）；Steward、Artisan、经验晋升、注入扫描、
  种子自动评审与管家对话在循环边界读取开关。

### 变更
- 控制台菜单末尾调整为「系统设置」在「运行状态」之前；管理员账号菜单新增系统设置入口；README/CHANGELOG/文档同步；
  前端单测 25 项、Playwright 10 项覆盖新页面。

## [1.1.0] - 2026-12-24

### 新增
- 控制台品牌升级为 **Molt造物者-递归自我改进系统(RSI)**：新总览描述、品牌页脚（产品 · API · 账本 · 服务器时间）与菜单顺序
  总览、种子、世界源、角色、需求、功能树、知识、任务、版本、事件（运行状态置尾）。
- 控制台登录鉴权与管理（schema v6 新增 `users`、`sessions`、`menus`、`chat_messages`）：登录页、Cookie 会话、初始 `admin` 账号
  （默认密码 `admin123`，可用 `MOLT_ADMIN_PASSWORD` 覆盖）、右上角账号菜单（更改密码 / 用户管理 / 菜单管理 / 注销）、
  用户增删改与角色保护、菜单管理（排序/中英名称/启停/增删改）；所有写端点要求登录的操作员/管理员并写入审计。
- 种子在线编辑：`POST /api/v1/seed` 保存 `seed/SEED.md`、记录种子版本，随后调用管家 Steward 创建/更新种子需求卡，
  在无在制任务时派发新任务。
- 管家对话窗口（`/api/v1/chat`）：人工提需求与纠偏，可勾选同时创建需求卡（配置 LLM 时走模型，否则规则兜底）。
- 总览右上角启动/停止自进化按钮（`POST /api/v1/control`，基于 Anchor 空转标记）与版本列表回滚按钮
  （`POST /api/v1/versions/rollback`）。
- 版本列表新增发版时间（`released_at`，取自 `deploy_ok` 事件）。
- 需求详情改为弹框对话框并优化布局（保留 URL 深链、关闭与 Esc）。
- 自演化发版说明：工匠提交备注包含需求/任务功能标题，管家创建带功能说明的附注部署 tag 并写入 `deploy_requested` 审计。

### 变更
- 写操作经鉴权开放后，更新页脚、文档与界面的“只读”标识；README 简介改为 Molt造物者 RSI 框架描述（双语镜像）。
- 控制台 E2E 增加导航/账号菜单、种子编辑、版本回滚场景；前端单测覆盖种子编辑、发版时间/回滚与启停控制。

### 移除
- 下线旧内联看板（F2-3，对下个主版本为破坏性变更）：`src/molt/dashboard.py` 不再内嵌旧 HTML 页面、`collect_state()`、
  `MOLT_UI=legacy` 开关与 `/api/state`；看板只托管 `web/out` 静态导出（导出缺失返回 503 `console_not_built`），
  未知 `/api/*` 路径返回 JSON 404。

## [1.0.0] - 2026-12-24

### 新增
- 提案状态机（B-05）：拆分提案受 CAS 状态机保护——数据库级单飞行（部分唯一索引）、冷却、代（generation）
  上限与回滚规则；只有当前激活的 promoted 提案可回滚，回滚后不消耗代。Steward 拆分超限需求时申请提案，Anchor
  部署成功提升、部署失败关闭，拒绝时写 `proposal_refused` 审计事件。
- 三层经验（B-06）：Episode（单次失败轨迹）永不进提示词；Lesson 需至少 2 条独立证据或 operator 来源；
  Workflow 需 4 条；同 key 的 Episode 自动升级，已定层知识冲突进入冲突队列，过期/衰减的 Lesson 不再注入；
  知识接口与控制台展示层级、衰减与冲突徽标。
- 预算语义化与源预算（B-07）：LLM 预算提供 `end_reason`/快照、重启恢复已花费、日志/审计/看板区分
  `budget_exhausted` 与普通失败；Artisan 预算耗尽不计尝试次数并放回队列；Scout 的 LLM 调用计入 `cycle_done`；
  arXiv/GitHub 请求配额与持久化 429 冷却合并为总览页的源预算视图。
- 评测任务前缀排除（B-08）：`rsi-eval-` / `evolution-eval-` 前缀的条目、草稿、需求、任务与知识写入在
  Scout/Planner/Steward/经验层全部跳过，评测回放不会递归产生新提案。
- 发布/台账校验（B-09）：`scripts/verify_milestones.py` 比对 MILESTONES §0 的需求/任务/知识计数、active、schema
  与审计标记同实时账本，并接入 `verify_release.sh`；密钥卫生（B-10）在账本审计写入前统一脱敏，并新增
  repo/state/账本扫描（`scripts/secret_hygiene.py`）作为 CI 与发布闸门。
- Scout 默认每 2 小时巡查一次世界（`MOLT_SCOUT_INTERVAL_SECONDS=7200`）；空闲退避不会缩短到低于配置的基准间隔。
- 工程基线：统一任务入口（`scripts/tasks.py`，含 `compile`、`test`、`test-auto`、`lint`、`typecheck`、
  `audit`、`redline`、`ci`）、红线守卫脚本 `scripts/redline_check.py`、环境变量模板 `.env.example`，
  以及完整的 `pyproject` 元数据（可选 `dashboard` / `dev` 依赖组与 `molt` 命令行入口）。
- 账本结构版本化：用 `PRAGMA user_version` 管理编号迁移（幂等），`tasks` 表新增 `failure_class`
  列用于确定性失败归因。
- 双语 README（`README.md` / `README.zh-CN.md`）、双语 CHANGELOG 与开发规范（`docs/开发规范.md`）。
- 里程碑进度台账 `docs/MILESTONES.md`，作为唯一进度真相源。
- 运维工具：`molt backup`（`VACUUM INTO` 生成并校验备份，自动裁剪旧备份）、`molt restore`（拒绝哈希链损坏的
  备份，恢复前保留安全副本）、`molt retention`（默认 dry-run；清理旧版本快照、已结束任务的产物与 worktree、
  旧备份，同时保护 active/previous/pending 版本）。
- 就绪检查：`molt doctor` 与看板 `GET /api/ready`（未就绪返回 503）共用一套检查——state 目录可写、账本完整性/
  可写/结构版本/审计链、active 快照、角色心跳（空转停止时可选）、磁盘余量；`GET /api/health` 返回服务名与结构版本。
- Anchor 单实例：`state/anchor.lock` 记录 pid、启动时间与主机名；第二个 Anchor 直接退出，陈旧锁可接管；收到
  SIGINT/SIGTERM 时优雅退出——停掉三个角色、写入 `shutdown` 审计事件并释放锁。
- 结构化日志：角色日志行带 ISO 时间、级别与角色名；Anchor 启动时按天轮转日志（轮转文件保留 14 天）。
- 控制台 API：`GET /api/v1/summary`（小于 4KB 的紧凑状态源，带 `schema_version`、`ETag` 与
  `If-None-Match` 304 支持；易变时间字段不参与 ETag 计算）、可选开发 CORS（`MOLT_DEV_CORS=1`），以及静态
  控制台托管——`MOLT_UI=next`（默认）时看板在 `/` 托管导出的 `web/out` 并支持 SPA 回退，`MOLT_UI=legacy`
  继续提供内联 HTML 页面；未知 `/api/*` 路径返回 JSON 404。
- Next.js 控制台（F0）：`web/` App Router 静态导出控制台，含总览页（版本卡、审计与连接徽标、空转停止/部署失败
  横幅、角色实时卡、账本计数、最近事件、只读声明），浅色/深色主题切换（默认浅色）与中/英语言切换（默认中文）。
  全部文案走 `t(key)` 字典；`scripts/check_i18n.py`（已进 `tasks.py ci`）校验双语 key 对齐与代码中字面 key 均存在。
  `tasks.py` 新增 `i18n` 与 `web-build`（npmmirror 源 npm ci、typecheck、静态导出）。
- 控制台页面与分页 API（F1）：`/api/v1` 下新增只读接口——需求（筛选/搜索/分页/详情含需求卡原文、关联任务与
  事件）、任务（列表、详情、带路径限制的产物文本读取）、事件（`before_id`/`after_id` 游标分页 + 角色/动作/
  对象筛选）、功能树、种子、版本、知识、世界源；控制台共 10 个页面（总览、角色、需求、任务、事件、功能树、
  种子、版本、知识、世界源），筛选/分页/详情面板状态写入 URL 查询参数，事件流支持游标增量与 JSON 详情展开，
  任务详情可查看产物内容，事件动作带中文标签。新控制台不再调用 `/api/state`，旧接口仅保留给 `MOLT_UI=legacy`。
- 运维页与接口（F2-2）：`GET /api/v1/ops` 暴露与 `molt doctor` / `/api/ready` 同源的检查（`ready`、`failed`、
  `warnings`、逐项 level/required/detail）；控制台 `/ops` 页展示就绪状态、失败/警告横幅与完整检查表；任务详情
  展示 `failure_class`。
- 前端质量门（F2-1）：脱敏 fixture 导出脚本（`scripts/export_web_fixtures.py` → `web/src/test/fixtures`）、
  vitest + Testing Library + MSW 单测、ESLint flat 配置、Playwright e2e（6 条 Chrome 场景，含浅/深两套主题的
  axe 可访问性扫描，serious/critical 为 0）、首屏 JS gzip 预算检查（`scripts/check_bundle.py`，180KB；已以
  `web-bundle` 接入 `tasks.py ci`，未构建 `web/out` 时优雅跳过）。`tasks.py` 新增 `web-lint`、`web-test`、
  `web-e2e`、`web-bundle`、`web-ci`。主题对比度修正：浅色主题加深 muted 文字，深色主题新增 `--accent-contrast`
  让激活态 chip 保持可读。
- 内核接线（P2）：Steward 验收要求给出证据引文并逐字校验（`check_verdict_evidence`），LLM 判定 satisfied
  但引文伪造时强制不通过；共享日预算（`MOLT_LLM_BUDGET_MAX`，默认每 UTC 日 60 次）接入 Scout（planner）与
  Artisan——耗尽时记 `budget_exhausted` 事件、任务回队列且不计尝试次数；Artisan 记忆注入改走准入闸门、
  版本重验、条数/字符上限与测试代码剔除（新增 `src/molt/prompt_budget.py`），写入 `used_knowledge`/
  `derived_from` 血缘边；`planner.generate_requirements` 对历史经验案例做裁剪并记录丢弃条数。
- 注入扫描接入闭环提示词路径：新增 `src/molt/injection_scan.py`（`scan_text`：中英文指令式特征正则 +
  percent/HTML 解码复检），`planner.build_user_prompt` 对每条世界条目调用并把可疑条数写入
  `LAST_PROMPT_BUDGET['injection_suspicious']`；Artisan 模型输出预算提升到 8000（并提示测试文件精简）；
  Steward 评审提示要求避免引用含耗时/随机数的行，防止证据引文被改写。
- 注入命中落账（闭环交付）：`planner.build_user_prompt` 将可疑条目记入 `LAST_PROMPT_BUDGET['injection_items']`，
  `generate_requirements` 有命中时写一条 `injection_suspicious` 审计事件（entity=`planner:items`，details 含
  count/items），`scout.run_cycle` 的 cycle_done 增 `injection_suspicious` 计数；`GET /api/v1/sources` 返回
  `injection_scan_enabled: true` 与最近 10 条 `injection_events`（count/items/patterns），`/sources` 页面以表格展示。
- 内核守卫 W-02/W-03/W-07 全链路接线：Steward 在 LLM 评审前先跑 `verifier_guard.flag_verification_bypass`
  （削弱验证的 diff 直接拒收），合并前用 `world.accept_verdict` 在 worktree 重跑抽样测试文件，并把候选测试结果与
  新增 `src/molt/regression.py`（`run_suite` / `regression_guard`）缓存的 active 版本基线对比；Anchor 在
  `state/baselines/` 按版本缓存基线，候选若使任一基线已通过测试回归则回滚部署（`deploy_regression_failed`）。
- 新增 `tests/contract/` 契约层（16 项离线测试）：队列式 `FakeLLMClient` + 临时 git 仓库端到端驱动
  `scout.run_cycle`、`artisan.process_task`、`steward.review_task`、`anchor.handle_pending`，不联网、不调用真实
  LLM；覆盖率基线已记录（主套 + tests/auto 合并覆盖 `src/molt` 80%）。
- 评测工程（E2-2 / B-04）：`failure_taxonomy` 把任务驳回、模型失败与部署失败确定性归为六类
  （tests_failed / model_truncated / rules_rejected / review_rejected / budget_exhausted / deploy_failed），
  Steward/Artisan/Anchor 在任务与审计中记录 `failure_class`；`scripts/eval_replay.py` 离线回放固定的
  9 题基线集（`docs/evals/replay_set.json`），写出 `docs/evals/replay-report.md` 与 `baseline.json`
  （含 failure_class 分布、0.15 的 CV 门与 shortcut 扫描）并落 `eval_replay` 审计事件；首次基线：
  3 次重复 solve_rate 均 1.000、CV 0.000，分布 model_truncated=9 / review_rejected=5 / rules_rejected=2，
  shortcut 0。
- 发版纪律（E3-1）：`scripts/verify_release.sh` 对发版执行六项闸门——完整 CI、账本审计链、红线守卫、
  `molt doctor` 就绪、active 快照与回归基线缓存、产品版本号与 CHANGELOG 一致性；`scripts/rollback_drill.sh`
  在隔离工作区演练四步 Anchor 回滚（健康切换、回归回滚、缺快照拒绝、手工回退）并把结果写入
  `docs/runbooks/rollback-drill.md`；发版流程见 `docs/runbooks/release.md`；产品版本在 1.0.0 阶段门前保持 `0.1.0`。
- 知识库信任分级（B-03，schema v3）：`knowledge` 增 `trust / source / sha256 / expires_at`；旧行迁移为
  `trust=legacy` 并退出提示词；`Ledger.add_knowledge` 升级为白名单写入闸（来源白名单、trust 校验、URL/凭据/超长
  清洗、ISO 过期时间、sha256）；Artisan/Planner 历史经验/self snapshot 只读 `operator`/`internal_verified`
  且未过期条目（`recent_prompt_knowledge`）；`GET /api/v1/knowledge` 返回新字段，`/knowledge` 展示信任徽标、
  过期时间、来源与哈希；运维文档见 `docs/adr/`（4 篇）与 `docs/runbooks/`（启动/停机/部署/回滚/排障）。

### 变更
- 证据逐字校验改为标准化后比对：换行统一（CRLF/CR→LF）、容忍空白重排与 diff 行首 `+`/`-` 标记被去掉、
  支持 tests/diff 别名；`task_rejected` 审计 details 记录评审证据 items，便于复盘假阳性。
- 提示词脱敏范围扩大：隐藏审计用例编号（`AUDIT-CASE-*`）也会被替换为 `[redacted]`，此前只替换整句正文。
- 代码卫生：lint 与类型检查基线清零；Steward 的暂停状态改为模块级变量；不改变行为。

### 移除
- MVP 遗留的文件版 seen 导入逻辑（`state/seen.json`），以及运行时遗留物（旧启动 bat、过期任务 worktree、
  已合并的 `auto/task-*` 分支）。

## [0.1.0] - 2026-12-24

### 新增
- 自我迭代 MVP 闭环：Scout → Ledger → Steward → Artisan → Anchor，角色运行在不可变版本快照上，支持自动部署与回滚。
- 共享账本（`state/ledger.sqlite`，WAL）：哈希链审计事件、需求卡、任务租约、产物、经验、种子、功能节点与 meta 状态。
- 世界源抓取（arXiv、GitHub）：seen 去重、时间窗口游标、请求间隔与 429 冷却；LLM 生成需求卡并做规模/来源/路径/去重前置过滤。
- 空转处理：空轮次退避，以及空转停止 + 定时探测唤醒。
- 只读看板（`/api/state`、`/health`）与隐藏审计部署闸门。
