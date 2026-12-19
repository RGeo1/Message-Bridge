# 2026-12-19 绑定后一键开启远程模式

- 分支：`feat/enable-remote-card` → PR #32 → main `9168c95`（已合并，CI green）

## 背景

新用户流程需要「绑定群 → 终端里 cd 项目 → feishu-bridge remote on → 重启会话」，
其中 `remote on` 是纯机械步骤，容易漏做或做错目录。

## 改动

- `binding_done_card` 新增 `offer_remote`：当项目尚未安装 hooks/MCP 时，
  完成卡追加「开启远程模式 / 稍后」两个按钮。
- 触发路径：`/bind`、初始化卡表单绑定都按 `hooks_status(project)` 判断。
- 动作处理 `enable_remote`：
  - 校验项目确实绑定在当前群（防止跨群操作）
  - 选「开启」：安装 hooks、全局模式切 `remote`、确保 serve 运行，
    并提示重启该项目的 Claude 会话
  - 选「稍后」：提示可在项目目录运行 `feishu-bridge remote on`
- 测试：开启路径（安装 + 模式）与稍后路径；`pytest -q` → 253 passed。

## 边界

- 只写项目级 `.claude/settings.json` / `.mcp.json`（合并 + 备份），不改业务代码。
- 模式是全局的；已有 remote 行为不变。
