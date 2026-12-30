# Runbook：优雅停机

## 停止闭环（anchor + 三角色）

1. 找到 anchor pid：

```bash
powershell.exe -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { \$_.CommandLine -like '*-m molt anchor*' -and \$_.Name -like 'python*' } | Select-Object ProcessId | Format-Table -AutoSize"
```

2. 发送 SIGTERM（Windows 下不要用 `taskkill //F`，在当前 bash 会报“无效参数”；用 Python `os.kill` 发送信号 15）：

```bash
E:/Python/Python312/python -c "import os,sys; os.kill(int(sys.argv[1]), 15)" <anchor_pid>
```

anchor 会收到 SIGTERM → 标记 stop_requested → 在当前循环结束后 `shutdown()`：停止三个子进程、写 `anchor/shutdown` 审计、释放 `state/anchor.lock`。

3. 检查是否有旧子进程遗留（见排障 7）：若 pid 的父进程已死而 CommandLine 仍含 `-m molt`，逐个温和终止：

```bash
E:/Python/Python312/python -c "import os,signal; [os.kill(p, 15) for p in (<pid1>, <pid2>)]"
```

4. 确认进程空、锁释放：

```bash
powershell.exe -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { \$_.CommandLine -like '*-m molt *' -and \$_.Name -like 'python*' } | Select-Object ProcessId, CommandLine | Format-Table -AutoSize"
ls state/anchor.lock 2>/dev/null || echo "lock released"
```

## 停止看板

找到 `.venv/Scripts/python.exe -m molt dashboard --port 8899` 的 pid 并发送 SIGTERM（同上 os.kill(pid, 15)）。停机后 `/api/ready` 返回 503 属预期。

## 停机前注意

- 尽量在无 queued/leased/done 任务时停机：若部署/重启打断正在租用的任务，需要清理 worktree/branch 并 `ledger.release_unattempted_lease(task_id)` + 审计 `task_requeued`（attempts 减 1，回 queued）。
- 停机不会删除账本/快照/基线；重启后按 active_version 恢复。
