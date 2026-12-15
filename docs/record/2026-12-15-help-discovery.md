# 命令可发现性：帮助卡与入群欢迎

- 日期：2026-12-15
- 结论：**实现完成，单测通过；help 卡样张已发送，入群事件待控制台订阅**
- 分支：`feat/help-discovery`
- 测试：150 passed

## 解决的痛点

用户可能不知道有哪些命令、忘了命令或忘了命令的作用；`/help` 本身也不容易被发现。

## 分层方案

1. **入群欢迎**：订阅 `im.chat.member.bot.added_v1` 后，机器人被拉进群会自动发欢迎语 + 帮助卡；未配置项目则发配置指引卡。
2. **被动兜底**：@机器人 发送非命令文本、未知命令 → 自动回帮助卡（带“没有识别”说明）。
3. **`/help` 卡**：完整命令列表，含用途与示例；`/help run` 等返回单命令详情。
4. **别名**：`/help`、`/?`、`/？`、`/菜单`、`/指令`、`/命令`、`/帮助`、`/h`；不带斜杠的“帮助/help/菜单”等也触发。
5. **无参数提示**：`/run` 不带任务 → `/run` 帮助卡；`/progress` 参数错误 → progress 帮助卡。

## 实现

- 新增 `bridge/help.py`：`HELP_TOPICS`、`help_card()`、`unconfigured_card()`、`welcome_text()`。
- `bridge/commands.py`：帮助别名；不带斜杠只识别帮助，避免普通文本被误当 `/run`。
- `bridge/message_handler.py`：帮助卡发送与兜底；`make_bot_added_handler`。
- `bridge/feishu.py`：注册 `im.chat.member.bot.added_v1`，归一化后交给 worker。
- `bridge/main.py`：serve 接线 `on_bot_added`。
- 卡片复用 Card 2.0（`bridge/card2.py`）。

## 验证

- `pytest -q` → 150 passed；新增帮助/别名/兜底/入群测试。
- 已发送样张：完整帮助卡、`/help run` 主题卡、未配置群提示卡。
- 发送过程中再次遇到 Feishu REST 10054；**重试生效**，消息成功送达。

## 待真实测试

- 控制台订阅 `im.chat.member.bot.added_v1` 后，把机器人拉进测试群，确认欢迎 + 帮助卡。
- 群里 `/help`、`/help run`、@机器人“怎么用”的实际点测。
