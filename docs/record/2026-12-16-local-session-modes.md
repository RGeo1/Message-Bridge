# 本地 Claude Code 会话接入：本地 / 远程模式

- 日期：2026-12-16
- 结论：**PASS，PR #17 已合并；原生计划弹窗不可远程**
- 测试：197 passed

## 场景

用户在本地 Claude Code（PyCharm/终端）开发项目，临时离开（健身/会议）时仍希望：
- 飞书收到 HITL 与进度
- 在飞书完成权限/问题回答
- 回来后切回本地模式，继续原生交互

## 关键发现

1. **PreToolUse hook 可以阻塞并返回 allow/deny**，用于远程权限；`command + args` 方式无需 Git Bash。
2. **原生 AskUserQuestion / ExitPlanMode 在交互式本地会话里由 UI 抢先**，hook 不会触发：
   - 原生 AskUserQuestion 会直接显示本地选项
   - ExitPlanMode 计划弹窗也在 hook 前
   - 因此“原生弹窗 + 飞书同时双向同步、任一端回答”无法通过官方扩展点实现
3. 远程问题的可靠通道：禁用原生 AskUserQuestion，改用 MCP `mcp__bridge__ask_user`。
4. 远程计划审批：本地原生 plan 弹窗无法拦截；改用 MCP 问题卡（批准/修改），或使用 `/run` 托管会话。

## 模式设计

- **local（默认）**：hook CLI 直接退出；原生权限/问题/计划弹窗；不发飞书卡；进度也关闭。
- **remote**：hook CLI 转发到 bridge；权限卡、MCP 问题卡、进度卡；项目设置 `permissions.deny` 禁用原生 AskUserQuestion；每次输入注入 MCP 指令。
- **一条命令**：`feishu-bridge remote on` 自动安装 hooks（如未安装）、确保 serve 运行、切远程；`remote off` 切回本地。`remote status/toggle` 可查/切换。切换后仍需重启/continue 本地会话以应用 AskUserQuestion 禁用。
- 模式保存在 `mode.json`；`feishu-bridge mode local|remote|status` 切换。
- AskUserQuestion 禁用是项目设置在启动时快照，因此切换模式后需重启/`claude --continue` 本地会话；权限/进度 hook 即时生效。
- `auto` / `bypassPermissions` / `dontAsk` 仍尊重本地自动处理，不发权限卡；远程权限确认用 default/manual。

## 实现

- `bridge/hook.py`：hook CLI，读取 stdin、检查 mode、POST `/hook`、输出 hook JSON；bridge 不可达/本地模式直接放行。
- `bridge/hooks_service.py`：按 session 复用 ClaudeHost 的权限/计划/问题卡；UserPromptSubmit 注入 MCP 指令；进度 reporter。
- `bridge/mcp_server.py`：stdio MCP `ask_user`，POST `/hook` 等飞书回答。
- `bridge/hooks_install.py`：安装/卸载 hooks + `.mcp.json`；跟踪已安装项目；`apply_mode` 增删 AskUserQuestion deny。
- `bridge/mode.py`：local/remote 状态。
- `bridge/control.py`：`POST /hook`。
- 超时：`hook_timeout_s` 默认 1800 秒；hook 设置 timeout 1860；MCP timeout 1,860,000ms。

## E2E 结果

| 场景 | 结果 |
|---|---|
| 本地模式执行 PowerShell | 无飞书卡，本地执行 `BACK_LOCAL_OK` |
| 远程模式 default 权限 | 飞书权限卡 → 允许 → `REMOTE_MODE_OK` |
| 远程模式 auto | 不发权限卡，直接执行 `AUTO_MODE_OK` |
| 远程 MCP 问题 | 飞书 A/B 卡 → 选 A → 本地收到 A |
| 启动/完成卡 | `progress started/finished` 正常 |
| 模式切换 | local/remote 状态与设置 deny 正确 |

## 已知限制

- 交互式原生 plan 弹窗无法远程；用 MCP「批准/修改」或 `/run` 托管会话。
- 远程模式不能远程停止本地会话。
- 严格远程切换需要重启/continue 本地 Claude Code 会话。
- MCP 启动偶发 30 秒超时（瞬时）；可提高 `MCP_TIMEOUT`。

## 测试

- `tests/test_hooks.py`：安装/卸载、mode、remote on/off、hook CLI 映射、本地模式跳过、UserPromptSubmit 注入、特殊工具。
- 197 passed。
