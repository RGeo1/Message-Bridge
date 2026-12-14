# 组合卡片模式

- 日期：2026-12-14
- 结论：**PASS**
- 基线：`ed4d7e1 feat: multi-select and free-text ask_user cards`

## 语义

| 模型传入 | 卡片 |
|---|---|
| `options` | 单选 |
| `options` + `multi_select` | 多选（toggle + 提交） |
| `options` + `allow_free_text` | 单选+文本（选项按钮或输入后提交文本） |
| `options` + `multi_select` + `allow_free_text` | 多选+文本（toggle + 输入 + 提交） |
| `allow_free_text`（无 options） | 纯文本 |
| `multi_select` 无 options、无文本 | 返回“没有提供选项” |

「单选 + 多选」不是独立模式：`multi_select=true` 就是多选。

## 实点

### 单选+文本

- 卡片：选项按钮 + 输入框 + 「提交文本」 + 「取消回答」
- 实测点击「方案A」→ `SINGLE_TEXT_DONE: 方案A`，卡片 748ms 更新
- 文本路径由单测覆盖（`test_single_text_submit_uses_text`）

### 多选+文本

- 卡片：选项 toggle + 输入框 + 「提交」 + 「取消回答」
- 实测：
  - toggle 缓存 1006ms、直连 982ms
  - 输入 `123` → 提交 1012ms
  - 模型收到：`选项：缓存, 直连；补充：123`
- 空选择且空文本会提示「至少选择一个或输入内容」

## 状态

- 新增 pending kind：`single_text`、`multi_text`
- `toggle` 同时支持 `multi` / `multi_text`
- 回填格式：
  - `multi_text:{"selected":[0,1],"text":"123"}`
  - `text:<content>`
  - `option:<index>`
- 卡片更新约 0.7–1.0 秒

## 测试

48 tests passed，覆盖：

- 单选+文本的选项点击 / 文本提交
- 多选+文本的 toggle + 提交合并
- 多选+文本空提交拒绝
- 卡片结构（选项按钮 + form input + submit）

## 限制

- 一次 `ask_user` 仍只支持一个问题。
- 多选+文本的文本为可选补充；只有选项或只有文本都可以提交。
