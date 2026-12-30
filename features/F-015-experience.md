# F-015 三层经验记忆

id: F-015
parent:
title: 三层经验记忆（Episode → Lesson → Workflow）
status: deployed
deps: F-001, F-003

## 验收标准

- Episode→Lesson（≥2 独立证据）→Workflow（4 条证据）自动升级；已存在 lesson 时不重复报 promoted
- 记录包含冲突检测与衰减过期；知识信任分级（operator / internal_verified / legacy）
- 经验进入 artisan/steward 提示词前经过记忆闸门裁剪（条数 / 字符上限）

## 说明

`src/molt/experience.py`、`prompt_budget.py`、`memory_gate.py`。
