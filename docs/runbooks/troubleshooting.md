# Runbook：排障与踩坑

## 1. 看板起不来 / 报 on_startup

系统 Python（3.12）缺 fastapi/httpx 依赖，必须用 `.venv`：

```bash
cd /d/AI/molt && PYTHONPATH=src .venv/Scripts/python.exe -m molt dashboard --port 8899
```

## 2. `/api/ready` 503 / 三角色 heartbeat FAIL

- 先看 `state/logs/{scout,steward,artisan}.log` 尾部；
- `state/anchor.lock` 占用但 pid 已死 → 新 anchor 会自动接管陈旧锁；
- 心跳阈值：scout 420s、steward/artisan 120s；刚启动 25s 内允许尚未写心跳（SPAWN_GRACE_SECONDS）。

## 3. 证据闸误杀（历史：task #65/#68/#69/#71/#73）

- 产物是 CRLF 而评审引文是 LF，或引文在 diff 中带 `+` 前缀：`verdict_evidence.py` 已标准化（CRLF→LF、空白折叠、去 diff 行前缀、别名）。
- 评审模型会改写测试耗时数字（如把 `Ran 137 tests in 0.384s` 写成 `0.402s`）→ Steward 提示已要求“不要引用含耗时/随机数的行，优先代码行与稳定输出”。
- 排查：查 `task_rejected` 审计 details 的 `evidence_unverified` / `evidence_items`；产物在 `state/artifacts/task-<id>/`。

## 4. 工匠 `model output is not valid JSON` / `output truncated`

- 模型输出嵌入大测试文件时易截断或 JSON 非法；已将 Artisan 输出预算提到 8000、提示要求测试文件精简，并把大卡拆小（模块卡 + 接线卡）。
- 预算耗尽：`llm_budget_YYYYMMDD.json`（默认 60 次/日，`MOLT_LLM_BUDGET_MAX` 可调）；耗尽时写 `budget_exhausted` 事件且不计 attempts（任务回 queued）。

## 5. 沙箱禁止词误伤文件名

`FORBIDDEN_PATTERNS` 含 `ledger\.py`、`api_key`、`subprocess`、`socket` 等。新测试若命名 `test_injection_ledger.py`，路径含 `ledger.py` 子串会被 `forbidden reference in path` 拒绝（task #77 attempt 1）→ 改名（如 `test_injection_audit.py`）即可。历史 task #13 因要求写 `evaluation/` 路径被拒（`new file path not allowed`）。

## 6. 任务被部署打断（租约孤儿）

部署重启角色时若任务处于 leased：代码已在工作区/分支但无人验收。清理并回队列：

```python
from pathlib import Path
from molt import sandbox
from molt.ledger import Ledger
led = Ledger("state/ledger.sqlite")
row = led.rows("SELECT id, worktree, branch FROM tasks WHERE id = ?", (TASK_ID,))[0]
if row["worktree"]:
    sandbox.remove_worktree(Path(".").resolve(), Path(row["worktree"]), row["branch"] or "")
led.release_unattempted_lease(TASK_ID)
led.audit("developer", "task_requeued", f"task:{TASK_ID}", {"reason": "deploy restarted artisan mid-task"})
led.close()
```

## 7. 重启 anchor 后出现双套角色（孤儿进程）

旧 anchor 被终止后其子进程可能仍存活（父 pid 已死的 `-m molt` 进程），会与新角色同时消费账本。排查并用温和信号清理旧 pid：

```bash
powershell.exe -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { \$_.CommandLine -like '*-m molt *' -and \$_.Name -like 'python*' } | Select-Object ProcessId, ParentProcessId, CommandLine | Format-Table -AutoSize -Wrap"
E:/Python/Python312/python -c "import os; [os.kill(p, 15) for p in (<orphan_pid>,)]"
```

注意：新 anchor 预热基线需要 ~12s；后台启动 anchor 的日志在后台会话或启动重定向里，不在 `state/logs/anchor.log`（除非重定向）。

## 8. Windows/bash 环境坑

- 停进程用 `E:/Python/Python312/python -c "import os,sys; os.kill(int(sys.argv[1]), 15)" <pid>`；`taskkill //F` 在本 shell 报“无效参数/选项 - '//F'”。
- 查 8899 PID：`netstat -ano | grep ":8899" | grep LISTENING | awk '{print $5}'`。
- 长驻进程用 `terminal(background=true)`；前台命令不要用 `&`。
- 读写 `.env` 等凭据一律避免二进制覆写；凭据值在日志/文档用 `[REDACTED]`。
- Windows 上删除测试临时目录前必须关闭 `Ledger` 连接（否则 WinError 32 / PermissionError 文件被占用）。
- `python` 系统版本 3.14 无 pymysql/pymysql 等依赖，角色/CI 固定用 `E:/Python/Python312/python`。
- 数据库查询 columns：events 表列为 `id, ts, actor, action, entity, details_json, prev_hash, event_hash`（没有 `details`）；requirements 验收字段是 `acceptance_json/change_points_json`。

## 9. 账本与审计

- 审计链异常：`PYTHONPATH=src E:/Python/Python312/python -m molt doctor` 或 `Ledger.verify_audit()`；`molt backup` 会同时校验 integrity/audit/schema。
- schema 版本：`PRAGMA user_version`（当前 3，含 knowledge 信任字段）；迁移由 `Ledger.__init__` 自动执行（编号迁移，幂等）。
- 迁移后旧知识行标 `trust=legacy`，不进入提示词（见 `docs/adr/0004-knowledge-trust-tiers.md`）。

## 10. 测试与门禁

- 主套：`PYTHONPATH=src E:/Python/Python312/python -m unittest discover -s tests`；auto：`-s tests/auto`；contract：`discover -s tests/contract -t tests`（单独运行需 `-t tests` 以解析相对导入）。
- 全量 CI：`E:/Python/Python312/python scripts/tasks.py ci`（9 步）；前端：`cd web && npm run test && npm run lint && npm run typecheck && npm run build` 或 `E:/Python/Python312/python scripts/tasks.py web-ci`。
- 覆盖率基线：`coverage run --source=molt -m unittest discover -s tests` 后 `coverage run --append --source=molt -m unittest discover -s tests/auto`，`coverage report --include="src/molt/*"`。
- 回放评测：`PYTHONPATH=src E:/Python/Python312/python scripts/eval_replay.py ... --write-ledger`（见 `docs/evals/README.md`）。
