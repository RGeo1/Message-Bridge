# 2026-12-17 问题卡上下文：ask_user 新增 context

- 分支：`feat/ask-context` → PR #29 → main `e78606a`（已合并，CI green）

## 背景

用户在飞书收到选择卡时发现：卡片只有一句问题，终端里刚写的方案/上下文没有带过去，
无法判断，甚至无法做出选择。

根因：`ask_user` 只传 `question + options`，卡片渲染也只放问题本身。

## 改动

- MCP `ask_user` 新增 `context` 参数（可选字符串）。
- 端到端透传：`mcp_server` → `/hook` → `hooks_service` → `ClaudeHost` →
  pending payload → 卡片渲染。
- 六种问题卡（单选/多选/多选+文本/单选+文本/多问题/纯文本）都支持，
  在问题上方渲染「**上下文**」块 + 分隔线；上限 1500 字符，超限带截断标记。
- 卡片重渲染路径（多选 toggle、表单校验失败）从 pending payload 取 context，
  不会在选择过程中丢失。
- 远程模式 hook 指令新增要求：调用 `ask_user` 必须携带 `context`；
  MCP 工具描述与 instructions 同步说明。
- 测试：问题卡/单选+文本卡的上下文渲染与顺序；`pytest -q` → 246 passed。

## 边界

- context 是显式传入的摘要，不会自动同步整个终端对话；敏感内容仍经 `redact_text`。
- 本次会话的 MCP server 在启动时加载了旧 schema，需重启会话后 `context` 参数才生效；
  serve 已重启加载新卡片渲染。
