# Runbook：回滚

## 自动回滚（Anchor）

`handle_pending` 在以下情况自动回滚到 `prev`（`pending_previous` 或 active）：

1. 新版本心跳不健康（45s 超时）：审计 `deploy_failed`，写 meta `deploy_failed=pending`、`deploy_failed_req`，停新角色、用 `state/versions/<prev>/src` 重启（≤30s 健康等待），active 保持 prev。
2. 快照缺失：拒绝部署，写 meta `deploy_failed`，审计 `deploy_failed`（reason=missing snapshot）。
3. 回归门禁失败（W-07）：审计 `deploy_regression_failed`（details 含 failed 测试 id 与 `failure_class=deploy_failed`）→ 走同一回滚路径并审计 `deploy_failed`。

Steward 下一轮看到 `deploy_failed`：清该 meta、需求置 blocked、写 lesson「部署 <tag> 健康检查失败已回滚」、审计 `deploy_failed_handled`。

## 手工回退到上一版本（不丢账本）

```bash
cd /d/AI/molt
PYTHONPATH=src E:/Python/Python312/python - <<'PY'
from molt.ledger import Ledger
led = Ledger("state/ledger.sqlite")
cur = led.get_meta("active_version", "")
prev = led.get_meta("previous_version", "")
assert prev, "no previous_version recorded"
# 让 anchor 走一次部署：把 prev 作为 pending 重新切换（会先停新角色再按 prev 快照启动并跑基线门禁）
led.set_meta("pending_version", prev)
led.set_meta("pending_previous", cur)
led.set_meta("pending_req", "")
led.audit("developer", "rollback_requested", f"version:{prev}", {"from": cur, "to": prev})
print("pending rollback:", cur, "->", prev)
led.close()
PY
# 等待 anchor 完成切换后核对
PYTHONPATH=src E:/Python/Python312/python -c "from molt.ledger import Ledger; led=Ledger('state/ledger.sqlite'); print('active:', led.get_meta('active_version',''), 'prev:', led.get_meta('previous_version',''), 'pending:', led.get_meta('pending_version','') or '-'); led.close()"
curl -s -o /dev/null -w "ready=%{http_code}\n" http://127.0.0.1:8899/api/ready
```

注意：回退到旧版本后基线缓存若不存在（老版本无 `state/baselines/<ver>.json`），anchor 启动时会用当前仓库 tests + 该快照 src 计算并缓存（`_ensure_baseline`），门禁仍会执行。

## 紧急停闭环（先止血）

按 `shutdown.md` 停 anchor（自动停三角色）；看板只读可保留。问题定位后按 `startup.md` 重启。

## 账本备份与恢复

```bash
cd /d/AI/molt
# 备份（VACUUM INTO + 完整性 + 哈希链 + schema 校验，默认保留 10 份）
PYTHONPATH=src E:/Python/Python312/python -m molt backup --keep 10
# 校验某份备份
PYTHONPATH=src E:/Python/Python312/python -m molt backup-verify state/backups/<file>.sqlite
# 恢复（会先创建 pre-restore 安全副本；执行前先停 anchor/看板）
PYTHONPATH=src E:/Python/Python312/python -m molt restore state/backups/<file>.sqlite --force
# 磁盘保留策略（dry-run / 实删）
PYTHONPATH=src E:/Python/Python312/python -m molt retention --keep-versions 5
PYTHONPATH=src E:/Python/Python312/python -m molt retention --apply --keep-versions 5
```

恢复后运行 `PYTHONPATH=src E:/Python/Python312/python -m molt doctor` 与 `curl /api/ready` 复核。
