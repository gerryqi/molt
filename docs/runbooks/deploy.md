# Runbook：部署

## 机制（闭环自部署）

1. Artisan 在 `state/worktrees/task-<id>`（分支 `auto/task-<id>`）改代码并提交，产物写 `state/artifacts/task-<id>/{diff.patch,tests.log}`。
2. Steward 对 `status=done` 的任务执行 review：重新跑测试 → 反作弊 diff 守卫（W-02）→ LLM 评审 + 证据逐字闸（W-01）→ 抽查重跑（W-03）→ 回归守卫（W-07，对比 `state/baselines/<active>.json`）。全部通过才 `git merge --ff-only`、打 tag `v-<req_id>-t<task_id>`、`sandbox.snapshot_src(repo, tag)` 复制到 `state/versions/<tag>/src`，写 meta `pending_version/pending_previous/pending_req`，需求置 deployed，审计 `deploy_requested`。
3. Anchor 循环看到 `pending_version` → `handle_pending`：校验快照存在 → 停三角色 → 用 `<tag>/src` 启动 → 等待心跳健康（≤45s）→ 计算候选基线并与上一版基线对比（回归则审计 `deploy_regression_failed` 并回滚）→ 通过则更新 `active_version`/`previous_version`、清 pending、审计 `deploy_ok`、写 knowledge「Anchor 部署成功」。

## 手工快照部署（开发者轨道，如内核改动）

```bash
cd /d/AI/molt
# 1) 确认没有在途任务（queued/leased/done 为空），然后提交代码
git status --short && git add -A && git commit -m "..."
# 2) 创建快照并写 pending（脚本示例）
PYTHONPATH=src E:/Python/Python312/python - <<'PY'
from pathlib import Path
from molt import sandbox
from molt.ledger import Ledger
repo = Path(".").resolve()
led = Ledger("state/ledger.sqlite")
assert not led.rows("SELECT id FROM tasks WHERE status IN ('queued','leased','done')"), "tasks in flight"
tag = "v-20261224-<short-name>"
src = sandbox.snapshot_src(repo, tag)
active = led.get_meta("active_version", "")
led.set_meta("pending_version", tag); led.set_meta("pending_previous", active); led.set_meta("pending_req", "")
led.audit("developer", "deploy_requested", f"version:{tag}", {"req_id": "", "previous": active, "origin": "manual"})
print("snapshot:", src, "pending:", tag, "previous:", active)
led.close()
PY
```

3. 等待 anchor 处理（约 15–40s，含候选基线复跑；`state/baselines/` 会新增该 tag 的 json）：

```bash
PYTHONPATH=src E:/Python/Python312/python - <<'PY'
from molt.ledger import Ledger
led = Ledger("state/ledger.sqlite")
print("active:", led.get_meta("active_version",""), "prev:", led.get_meta("previous_version",""),
      "pending:", led.get_meta("pending_version","") or "-", "deploy_failed:", led.get_meta("deploy_failed","") or "-")
print([(e["id"], e["actor"], e["action"], e["entity"]) for e in led.rows("SELECT id, actor, action, entity FROM events ORDER BY id DESC LIMIT 8")])
led.close()
PY
ls state/baselines
curl -s -o /dev/null -w "ready=%{http_code}\n" http://127.0.0.1:8899/api/ready
```

## 注意

- 修改了监督器自身（`anchor.py`）时必须重启 anchor 进程（`molt anchor` 从工作区 `src` 运行），仅部署快照只重启三角色；重启 anchor 后清理孤儿角色进程（见 shutdown/排障）。
- 部署打断正在执行的任务：清理 `state/worktrees/task-<id>` 与 `auto/task-<id>` 分支，`release_unattempted_lease` 回队列并审计 `task_requeued`。
- 部署失败：`deploy_failed` / `deploy_failed_req` 由 Steward 下一轮处理（需求置 blocked、写 lesson、审计 `deploy_failed_handled`）。
- 若改了 `web/`：先 `cd web && npm run build` 重新生成 `web/out`（静态托管目录），再重启看板。
