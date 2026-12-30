# Runbook：启动

## 前置检查

```bash
cd /d/AI/molt
# 1) 看门狗/角色是否已有残留进程（应是空）
powershell.exe -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { \$_.CommandLine -like '*-m molt *' -and \$_.Name -like 'python*' } | Select-Object ProcessId, CommandLine | Format-Table -AutoSize -Wrap"
# 2) 账本状态与单实例锁
PYTHONPATH=src E:/Python/Python312/python -m molt doctor
ls state/anchor.lock 2>/dev/null && cat state/anchor.lock || echo "no lock"
# 3) 测试门禁（可选）
E:/Python/Python312/python scripts/tasks.py ci
```

`molt doctor` 在停机状态下必然报 3 项 heartbeat FAIL（未就绪），属预期。`state/anchor.lock` 若指向已死 pid，新的 anchor 会自动接管陈旧锁。

## 启动闭环（anchor 拉起 scout/steward/artisan）

```bash
cd /d/AI/molt
PYTHONPATH=src E:/Python/Python312/python -m molt anchor
```

- 使用 `terminal(background=true)` 启动为长驻进程（前台命令不要用 `&`）。
- anchor 首次启动会为当前 active 版本预热基线 `state/baselines/<active>.json`（跑 tests + tests/auto，约 12s）。
- 角色只运行 active 快照 `state/versions/<active>/src`，不直接运行工作区代码。
- Scout 默认每 2 小时（7200s）巡查一次，可用 `.env` 的 `MOLT_SCOUT_INTERVAL_SECONDS` 覆盖；休眠期间每 10s 写心跳，空闲退避不会低于基准间隔。
- 空闲停止阈值默认 24 小时（`MOLT_IDLE_HALT_SECONDS=86400`）；停机期间账本出现待办需求/任务或 `pending_version` 待部署时，Anchor 会自动 resume 并启动角色。
- 若 `molt_halted=1`（长时间无新条目自动停机/人工停机），账本出现待办或世界探测命中会自动唤醒；也可手工清除 meta `molt_halted` 并等待下一轮探针。

## 启动只读看板（托管 web/out，端口 8899）

```bash
cd /d/AI/molt
PYTHONPATH=src .venv/Scripts/python.exe -m molt dashboard --port 8899
```

看板必须用 `.venv`（系统 Python 缺 fastapi/httpx，`create_app` 会报 `Router.__init__() got an unexpected keyword argument 'on_startup'`）。

## 就绪验证

```bash
curl -s -o /dev/null -w "ready=%{http_code}\n" http://127.0.0.1:8899/api/ready     # 期望 200（停机时 503）
curl -s http://127.0.0.1:8899/api/v1/summary | head -c 300
PYTHONPATH=src E:/Python/Python312/python -c "from molt.ledger import Ledger; led=Ledger('state/ledger.sqlite'); print(led.get_meta('active_version',''), led.get_meta('pending_version','')); led.close()"
```

`/api/ready` 检查：账本可写、审计链校验、active 快照存在、三角色心跳新鲜。三角色心跳阈值 scout 420s / steward 120s / artisan 120s。
