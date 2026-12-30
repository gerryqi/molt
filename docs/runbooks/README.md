# 运行手册（Runbooks）

Molt 自我迭代系统的日常运维操作手册。所有命令默认在仓库根目录 `D:/AI/molt` 的 bash 中执行；角色进程使用 `E:/Python/Python312/python`，看板使用 `.venv`。

- [startup.md](startup.md)：启动（anchor + 三角色 + 看板 + 就绪探针）
- [shutdown.md](shutdown.md)：优雅停机与孤儿进程清理
- [deploy.md](deploy.md)：部署流程（闭环自部署 / 手工快照部署 / 门禁）
- [rollback.md](rollback.md)：自动回滚、手工回退版本与账本备份恢复
- [release.md](release.md)：发版纪律、`verify_release.sh` 八项闸门、`rollback_drill.sh` 回滚演练与流程（当前正式版 1.5.0，tag `v1.5.0`）
- [rollback-drill.md](rollback-drill.md)：最近一次隔离回滚演练记录（4/4 PASS + 审计链校验）
- [troubleshooting.md](troubleshooting.md)：排障与历史踩坑（Windows/Git Bash 特性、LLM、沙箱、账本等）

通用路径：仓库 `D:/AI/molt`；账本 `state/ledger.sqlite`；快照 `state/versions/<tag>/src`；基线 `state/baselines/<version>.json`；日志 `state/logs/*.log`；产物 `state/artifacts/task-<id>/`；临时/测试工作树 `state/worktrees/`。
