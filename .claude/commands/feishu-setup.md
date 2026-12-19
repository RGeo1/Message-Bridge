---
description: 配置 Feishu Dev Bridge（启动配置模式、自动白名单与群绑定）
---

你正在帮用户配置 Feishu Dev Bridge。按顺序执行，不要向用户索要或回显 App Secret。

1. 确认 CLI 可用：
   - 优先运行 `feishu-bridge --help`（全局工具安装后任意目录可用）
   - 仓库内可退回 `uv run feishu-bridge --help` 或 `.venv/Scripts/feishu-bridge.exe --help`
   - 都不可用时，提示用户安装：`uv tool install <GitHub Release wheel 链接>`

2. 检查凭证：
   - 查看 `%LOCALAPPDATA%\feishu-dev-bridge\.env` 是否包含 `FEISHU_APP_ID` 和 `FEISHU_APP_SECRET`。
   - 缺失时，告诉用户在该文件写入（不要读取/回显具体值）：
     `FEISHU_APP_ID=cli_xxx`
     `FEISHU_APP_SECRET=xxx`
   - 然后停止。

3. 启动配置模式：
   - 用 Bash 后台运行 `feishu-bridge setup`（`run_in_background: true`）。
   - 读取输出，确认出现“配置模式已开启”。

4. 告诉用户接下来只需在飞书操作：
   - 把机器人拉进项目群（建群时同时拉也可以）
   - 在群里 @机器人 发送项目目录的绝对路径（或提交初始化卡）
   - 首个发送者会自动加入白名单，绑定完成后配置模式自动结束。

5. 轮询状态：
   - 每 10 秒运行一次 `feishu-bridge setup-status`。
   - 直到 `active` 为 false 且 `project` 非空，或最多 15 分钟。
   - 不要输出任何凭证。

6. 成功后告诉用户：
   - 项目与群已绑定
   - 常用命令：`/run`、`/sessions`、`/stop <短 id>`、`/progress`、`/help`
   - 如需常驻可运行 `feishu-bridge autostart on --project <目录>`

7. 超时或失败：
   - 提示检查飞书控制台的事件订阅/权限/版本发布，以及是否只有一个 serve 长连接。
   - 也可以让用户先在群里 @机器人 发任意消息触发初始化卡。
