# 一条命令配置：`feishu-bridge setup` + Claude Code `/feishu-setup`

- 日期：2026-12-16
- 结论：**实现完成，184 tests；真实群 E2E 待完成**
- 分支：`feat/one-command-setup`

## 目标

把新用户流程从“配 `.env` → serve → @bot 取 open_id → 手改白名单 → 重启 → 绑群”压缩为：

1. `.env` 写入 App ID/Secret（一次性）
2. Claude Code 输入 `/feishu-setup`（或 `feishu-bridge setup`）
3. 飞书里拉机器人进群，@机器人 发送项目目录
4. 自动完成白名单、绑定、初始化；serve 继续运行

## 实现

- `bridge/setup.py`：`SetupState`（`setup-state.json`）
  - 15 分钟有效、单操作人
  - `claim_operator` 记录首个发送者
  - `note_binding` 在绑定成功后结束配置模式
- `Config.add_operator()` + `operators.json`
  - 配置模式发现的 open_id 持久化；加载时与 config.toml 白名单合并
- CLI：
  - `feishu-bridge setup [--ttl 900]`
  - 缺凭证时打印 `.env` 模板并退出
  - 若 serve 已在运行，只开启配置模式；否则启动 serve
  - `feishu-bridge setup-status` 输出状态
- 事件处理：
  - 未白名单发送者在配置模式内可被自动加入；白名单用户也会被记录为配置操作人
  - bot-added、初始化表单、消息路径绑定都会参与
  - 绑定成功打印 `[bridge] setup complete chat=... project=...`
- Claude Code 项目命令：`.claude/commands/feishu-setup.md`
  - 检查 CLI/凭证 → 后台启动 setup → 提示飞书操作 → 轮询 setup-status → 汇总
- README：
  - 「一条命令配置」：首次配置与其他项目
  - 明确 0.3.0 wheel 不含 setup，需手动流程

## 验证

- `pytest -q` → 184 passed（新增 setup 生命周期、operator 持久化、bootstrap、绑定完成）
- 已手工验证：`feishu-bridge setup` 在 serve 运行时开启配置模式，`setup-status` 输出 active 状态
- **待真实群 E2E**：新建群 → 拉机器人 → @bot 发目录 → 自动白名单/绑定 → setup-status 完成

## 安全

- 配置模式只在显式执行 `setup` 后开启，15 分钟过期
- 只接受第一个操作人；后续未知发送者仍被拒绝
- App Secret 只写本机 `.env`，不经过聊天
- 飞书控制台创建应用/权限/发布版本仍是一次性手动步骤
