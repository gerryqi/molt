# F-004 工匠（Artisan）

id: F-004
parent:
title: 工匠（Artisan）
status: deployed
deps: F-001, F-003

## 验收标准

- 在独立 git worktree 中改代码，只允许白名单文件与 tests/auto/test_*.py
- 用 LLM 产出 find/replace 编辑，应用后编译 + 全量测试通过才提交
- 提交分支与 diff 产物写回账本，失败带反馈重试

## 说明

长 LLM 调用期间后台线程维持心跳。
