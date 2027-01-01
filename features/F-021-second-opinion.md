# F-021 独立第二意见复审

id: F-021
parent:
title: 独立第二意见复审
status: deployed
deps: F-011, F-013

## 验收标准

- 第一审判定通过后再调一次独立复审（安全/正确性 + 可维护性），两者都通过才合并
- 复审不可用（调用失败/非 JSON）或预算不足时不阻塞合并，并记审计 `second_opinion`
- 运行时开关 `review.second_opinion`（默认开）

## 说明

`src/molt/reviewers.py`（`build_user`/`second_opinion`，只拒绝不批准）、`src/molt/steward.py::review_task`；
门禁模块已加入 frozen kernel。
