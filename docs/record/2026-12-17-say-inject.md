# 2026-12-17 `/say`：把消息注入当前本地 Claude Code 会话

- 分支：`feat/say-inject` → PR #27 → main `bddc7fc`（已合并，CI green）

## 背景

用户多次反馈：远程只回答问题不够，希望从飞书发指令让**当前本地的会话**继续执行。
`/run` 只能开新会话（SDK 托管），`claude --resume` 拒绝接管运行中的会话（C1 已验证）。

查证 Claude Code 2.1.351 后发现：每个交互会话会在 `~/.claude/sessions/<pid>.json`
公布 `messagingSocketPath`（Windows 命名管道）与 `peerProtocol`，配套
`<pid>.<hash>.key` 中保存 `peerToken`。管道协议为换行分隔 JSON：

```json
{"type":"auth","token":"<peerToken>"}
{"type":"user","message":{"role":"user","content":"..."}}
```

这是 Claude Code 的**内部协议**（`peerProtocol: 1`），未公开文档，版本升级可能变更。

## 改动

- 新增 `bridge/peer_session.py`：按项目 `cwd` 找到最新交互会话，校验协议版本，
  读取令牌，5 秒超时内写入 auth + user 两帧；失败抛 `PeerError`。
- 新增 `/say <文字>`：白名单校验后注入；约 4000 字符上限；成功回复会话短 id，
  失败回复具体原因（不静默改开新会话）。
- `/help`、`/help say`、README、CLAUDE.md 文档更新。
- 测试：会话匹配、非交互/协议版本拒绝、payload 帧内容、命令成功/失败/空参数；
  `pytest -q` → 244 passed。

## 验证

- 单测覆盖发现、令牌、帧格式与命令分支；`pytest -q` → 244 passed。
- **真实 E2E 通过**：用户从飞书发 `/say 你好，测试注入`，bridge 经命名管道注入，
  当前本地会话收到该用户消息并继续处理。首次投递未见额外审批弹窗
  （该机器上已允许或闸门放行）。

## 风险

- 内部协议可能随 Claude Code 升级失效；届时 `/say` 会明确报「协议版本不支持」。
- 仅同机同用户可用；不处理后台会话（`--bg`）与受限会话。
- 注入等同于远程向本地 agent 下指令，依赖白名单与 loopback 控制面保证权限。
