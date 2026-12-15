# 多问题卡执行计划

- 日期：2026-12-15
- 状态：已完成（2026-12-15）
- 目标版本：0.2.0
- 上游设计：`docs/designs/feishu-dev-bridge.md`、`docs/decisions/2026-12-13-c2-stream-json.md`

## 目标

一次 `ask_user` 可以在同一张飞书卡片里提出多个问题，用户逐题选择后一次性提交，减少卡片数量和点击轮次。

## 交互

1. 模型调用 `ask_user`，传 `questions` 数组：

```json
{
  "questions": [
    {"question": "选哪个方案？", "options": ["A", "B"], "multi_select": false, "allow_free_text": true},
    {"question": "涉及哪些模块？", "options": ["API", "UI", "DB"], "multi_select": true}
  ]
}
```

每题可加 `allow_free_text`：选项与“自行补充”**互斥**；填写补充文本后忽略选项，只回填文本。

2. bridge 创建 kind=`multi_question` 的 pending，发一张卡片：
   - 每题一个标题 + 选项按钮
   - 单选：点一个选项设为选中（`pick:<题号>:<选项号>`）
   - 多选：toggle（`toggle:<题号>:<选项号>`）
   - 「提交」+「取消回答」
3. 点选项只更新选中并刷新卡片，不立即回填。
4. 点「提交」时校验每题都已作答：
   - 单选：必须选中一个
   - 多选：至少选中一个
   - 未答完：提示「请回答所有问题」，pending 保持 open
5. 全部答完：resolve 为
   `multi_question:{"answers":[{"selected":[0]},{"selected":[0,2]}]}`
6. 模型收到：
   ```
   Q1: A
   Q2: API, DB
   ```

## 数据与状态

- pending payload：
  ```json
  {
    "questions": [
      {"question": "...", "options": ["..."], "multi_select": false, "selected": null},
      {"question": "...", "options": ["..."], "multi_select": true, "selected": []}
    ],
    "project": "..."
  }
  ```
- 单选 `selected` 为 int 或 null；多选为 int 列表。
- 新增 `PendingStore.select_question(pending_id, q_index, o_index)`：原子更新选中，不 claim。
- 提交时 `claim`，答案 JSON 落盘。

## 卡片

- 标题：`多问题 · <项目>`
- 每题：markdown 标题 + 选项按钮（✓/○）
- 选项按钮按 3 个一行分块
- 末尾：「提交」+「取消回答」
- 限制：最多 5 个问题、每题最多 5 个选项；超出直接返回工具错误

## 回填与结果

- `_ask_multi_question` 解析 answers，按题号拼接 `Qn: 选项文本`。
- `done_card` 详情列出每题的选中项。
- 超时：卡片变「已过期」，模型收到超时提示。
- 取消：返回「用户取消了回答」。

## 测试

- store：单选设置、少量切换、多选 toggle、非法题号/选项号、提交后不可再选。
- action handler：
  - pick/toggle 只更新不 resolve
  - 未答完提交被拒绝
  - 全部答完提交后 claimed，done card 含各题答案
- 卡片结构：每题按钮 choice 为 `pick/toggle:<q>:<o>`，含 submit/cancel。
- 实点 1：2 个问题（Q1 单选、Q2 多选），答完提交。
- 实点 2：每题选项+自由文本，Q1 选项+文本（文本优先）、Q2 纯文本。
- 实点 3：一卡四题混合——单选、多选、单选+文本、多选+文本。
- 单测：混合题型、重复提交幂等、超过 5 题/5 选项、缺题/空选项。

## 验收

- 一张卡回答多个问题，只回填一次。
- 单选/多选混用正确。
- 未答完不能提交。
- 51+ 单测通过；实点成功。

## 每题自由补充（已实现）

- `questions[i].allow_free_text = true`
- 带输入框的卡片使用**表单下拉 + 输入框 + 一次提交**：
  - 单选：`select_static`（`choice_N`）
  - 多选：`multi_select_static`（`choice_N`）
  - 补充文本：`input`（`answer_N`）
  - 表单内只有一次 `form_submit`
- **不使用中途 action 按钮**：飞书客户端在点击 action 按钮时会清空表单输入，因此带自由文本的题全部改为下拉，避免输入被重置。
- 选项与补充**互斥**：提交时若文本非空，忽略该题选项，只返回文本。
- 实测：Q1 下拉 A + 输入“补充一”，Q2 多选 X/Y + 输入“补充二”
  - `form={'choice_0':'0','choice_1':['0','1'],'answer_0':'补充一','answer_1':'补充二'}`
  - 模型收到 `Q1=补充一; Q2=补充二`
  - `pending`: `{"selected":[],"text":"补充一"}` / `{"selected":[],"text":"补充二"}`

## 不在本次范围

- 超过 5 个问题/选项（先限制）
