# F-019 发布纪律与安全门禁

id: F-019
parent:
title: 发布纪律与安全门禁
status: deployed
deps: F-001, F-005

## 验收标准

- `verify_release.sh` 八闸门：ci / audit_ok / redline / secrets / milestones / doctor / snapshot / version；`--skip-counts --skip-live` 供演示库自测（默认严格）
- `MILESTONES.md` 与账本数字一致性校验（`verify_milestones.py`，支持 `--skip-counts`）；回滚演练 4/4
- 密钥卫生三域扫描（repo / state / ledger）；红线守卫（frozen kernel）；prompt injection 扫描与审计
- 版本号四处一致 + 双语 CHANGELOG + tag

## 说明

`scripts/verify_release.sh`、`verify_milestones.py`、`secret_hygiene.py`、`redline_check.py`、`injection_scan.py`。
