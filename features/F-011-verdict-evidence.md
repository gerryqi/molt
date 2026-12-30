# F-011 验收证据闸与验收预检

id: F-011
parent:
title: 验收证据闸与验收预检
status: deployed
deps: F-003, F-004

## 验收标准

- 评审 verdict 的证据引文必须逐字出现在对应产物中（CRLF / 空白 / diff `+` 前缀归一化），否则拒收
- 引文为概述时按代码标识符匹配产物原文行替换后复检（`repair_quotes`），仍不符则拒收；修复写审计
- 验收标准「新增/新建」子句提到的文件未出现在 diff 中时，评审前直接拒收（`acceptance_precheck_failed`，不调 LLM）

## 说明

`src/molt/verdict_evidence.py` + `src/molt/acceptance_check.py`，steward 评审接线。
