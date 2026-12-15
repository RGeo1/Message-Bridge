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

## 每题自由补充（互斥）

- `allow_free_text: true` 的题在卡片底部有对应输入框（`answer_0`、`answer_1`…）
- 选项与补充**互斥**：提交时文本非空则忽略该题选项，只回填文本
- 实测两题：Q1 点方案A + 输入“补充一”，Q2 只输入“补充二”
  - `form={'answer_0':'补充一','answer_1':'补充二'}`
  - 模型收到 `Q1=补充一; Q2=补充二`
  - `pending`: `{"selected":[],"text":"补充一"}` / `{"selected":[],"text":"补充二"}`
- 另测单题纯文本：`form={'answer_0':'hello'}` → `Q1=hello`

## 限制

- 最多 5 题、每题 5 选项
- 单选/多选混用已支持；每题自由补充已支持（与选项互斥）
