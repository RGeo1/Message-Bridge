# ADR：C2（SDK / stream-json）作为主架构

- 日期：2026-12-13
- 状态：Accepted
- 取代：C1（hooks + `claude --resume` 续跑）
- 关联：`docs/record/2026-12-13-c1-killgate.md`、`docs/record/2026-12-13-c2-killgate.md`

## 背景

C1 计划用 `claude --resume <session-id> -p "<answer>" --bg` 回答飞书卡片。Kill-gate 证明：

- `--resume` 拒绝接管任何仍在运行的会话（阻塞或空闲）。
- `stop` 后可以 resume，但待决 tool call 已丢失，`-p` 只是新 user turn。
- `--fork-session` 只是分叉副本，解不开原会话。

因此 C1 无法回答权限、AskUserQuestion 或 plan review。

## 决策

**主架构改为 C2：bridge 通过 `claude-agent-sdk` 直接宿主 Claude 会话（headless + stream-json），不再依赖 `--resume` 接管运行中进程。**

具体机制：

1. **会话**：bridge 用 `ClaudeSDKClient` 启动/持有 Claude 会话；`session_id` 来自 init 事件。
2. **权限**：`can_use_tool` 回调 → 飞书卡片（允许/拒绝）→ 返回 `PermissionResultAllow/Deny`。
3. **问题**：保留内置 `AskUserQuestion`（避免破坏 gstack 技能），但用 SDK `PreToolUse` hook 拦截并引导改用自定义 MCP 工具 `mcp__bridge__ask_user` → 飞书卡片 → tool result 返回选择。
4. **传输**：飞书长连接（C0 已验证）负责发卡与收回调；bridge 只监听 loopback。
5. **恢复**：bridge 重启后，原 SDK 子进程已停止，可用 SDK `resume` 恢复会话（不受 C1 限制）。

## 影响

**收益**
- 真正能远程回答权限和问题，不再受运行中会话限制。
- 不需要 PTY 屏幕/按键注入，行为可测试。
- 会话生命周期由 bridge 掌握，便于幂等、超时、审计。

**代价**
- **工作流改变**：Claude 以 headless 方式运行，本机不再有原生 TUI；需要本地只读视图/日志。
- 实现量比 C1 大（原 C2 估 2–3 天）。
- Windows headless 下工具是 PowerShell 而非 Bash，`can_use_tool` 需同时处理两者。
- 依赖 `claude-agent-sdk` 与 Claude Code CLI 版本兼容。

## 不变的部分

- 每项目一个飞书群（`chat_id` 映射）继续有效。
- 只发摘要/文件名/选项/会话标识，不发代码/diff/密钥。
- bridge 不可用时，退回普通交互式 Claude Code。
- `open_id` 白名单继续作为操作人校验。

## 待定

- plan review / ExitPlanMode 的卡片呈现。
- 本地查看进度的形态（只读日志 / 本地 Web 面板）。
- 多会话并发与 bridge 重启后的恢复策略。
