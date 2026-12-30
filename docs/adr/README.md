# 架构决策记录（ADR）

本目录记录 Molt 自我迭代系统的关键架构决策。编号递增，状态为「已采纳」。中文书写（项目文档中文约定），代码标识符与命令保持英文。

- [0001](0001-static-export-console.md)：控制台采用 Next.js 静态导出，由 FastAPI 托管（1.1.0 起支持登录鉴权与受控写操作）
- [0002](0002-frozen-kernel-and-whitelist.md)：冻结内核 + 闭环可写白名单 + 需求卡拆卡策略
- [0003](0003-verification-gates.md)：验证闸门体系（证据逐字、反作弊 diff、抽查重跑、回归守卫与基线缓存）
- [0004](0004-knowledge-trust-tiers.md)：知识库信任分级、写入白名单与迁移策略
- [0005](0005-proposal-experience-budget-hygiene.md)：提案状态机、三层经验、预算语义、评测前缀排除与密钥卫生（B-05…B-10）
- [0006](0006-runtime-settings-and-feature-flags.md)：系统设置（Scout 调度 + 功能开关）存入账本热生效（1.2.0）
- [0007](0007-llm-round-tracing.md)：LLM 轮次轨迹落账与展示边界（1.3.0）
