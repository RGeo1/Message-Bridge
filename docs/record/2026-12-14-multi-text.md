# 多选与自由文本

- 日期：2026-12-14
- 结论：**PASS**
- 基线：`52c67e2 build: editable install and install guide`

## 多选

- `ask_user(question, options, multi_select=true)`
- 卡片：每个选项一个 toggle 按钮 + 「提交」+ 「取消回答」
- toggle 不解决 pending，只更新 `selected` 并刷新卡片
- 「提交」才 claim 并回填；未选择时提示「至少选择一个」

实测：

| 动作 | 卡片更新 |
|---|---|
| toggle README.md | 974ms |
| toggle CLAUDE.md | 860ms |
| toggle bridge/main.py | 998ms |
| 提交 | 885ms |

模型收到：`README.md, CLAUDE.md, bridge/main.py`。

## 自由文本

- `ask_user(question, allow_free_text=true)`
- 卡片：飞书 form + input（name=`answer`）+ 「提交」
- 回调通过 `action.form_value.answer` 取文本；为空时提示「请输入内容」

实测：

- 第一次因 form 内按钮缺少非空 `name` 发送失败（`name can not be empty string`）；补 `name="submit"` 后正常。
- 重测：`form={'answer': '测试'}`，卡片 798ms 更新，模型回复 `TEXT_DONE: 测试`。

## 状态模型

- `multi`：open 状态可多次 `toggle`；`submit` 时 `claim`，之后 toggle 无效。
- `text`：提交时 `claim`，文本以 `text:<content>` 回填。
- 单选取值仍为 `option:<index>`；多选为 `multi:0,2`。

## 测试

44 tests passed，覆盖：

- toggle 累积/取消选择、提交后不可再 toggle
- 多选空提交拒绝
- 文本 form_value 回填、空文本拒绝
- 多选卡/文本卡结构

## 限制

- 一次 `ask_user` 只支持一个问题。
- options 与自由文本同时提供时，当前优先走自由文本；组合输入未实现。
- 卡片更新约 0.8–1.0 秒，取决于飞书 PATCH。
