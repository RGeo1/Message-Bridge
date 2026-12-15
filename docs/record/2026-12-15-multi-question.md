# 多问题卡实点

- 日期：2026-12-15
- 结论：**PASS**
- 版本：0.1.0 + Unreleased
- 计划：`docs/plans/2026-12-15-multi-question-plan.md`

## 交互

- `ask_user` 传 `questions` 数组（最多 5 题、每题最多 5 选项）
- 每题可选单选或多选
- 点选项只更新选中并刷新卡片，不立即回填
- 全部答完后点「提交」才 claim 并回填
- 未答完提交：卡片提示「请回答所有问题：Qn」

## 实点

两题卡片：

- Q1 单选：方案A / 方案B
- Q2 多选：API / UI / DB

操作与回填：

| 动作 | 卡片更新 |
|---|---|
| pick Q1 方案A | 956ms |
| toggle Q2 API | 997ms |
| toggle Q2 UI | 858ms |
| 提交 | 910ms |

模型收到：

```
MULTI_Q_DONE: Q1=方案A; Q2=API, UI
```

`pending.json`：

```json
{"answers":[{"selected":[0]},{"selected":[0,1]}]}
```

## 环境问题

- 首次实点 SDK 初始化超时（`Control request timeout: initialize`），桥已连上飞书但未发卡。
- 停止卡住的 bridge，用最小 SDK 探针验证 `SDK_OK`，重试成功。
- 判定为环境/进程瞬时问题，不是多问题代码缺陷。

## 测试

55 passed，新增覆盖：

- `select_question`：单选设置、多选 toggle、非法题号/选项、提交后不可再选
- action handler：pick/toggle 不 resolve、未答完拒绝、全部答完提交
- 卡片结构：`pick/toggle:<q>:<o>`、submit、cancel

## 限制

- 每题不支持自由文本（后续）
- 最多 5 题、每题 5 选项
- 单选/多选混用已支持；多问题 + 自由文本组合未实现
