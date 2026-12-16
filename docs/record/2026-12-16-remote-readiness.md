# 2026-12-16 远程模式就绪检查与 serve 可靠性修复

## 背景

首次真实启用「本地 Claude Code + remote」时遇到三件事：

1. MCP `bridge` 服务只在会话启动时加载，重启前 `mcp__bridge__ask_user` 不可用（设计如此，但流程没讲清）。
2. `serve` 在半路处于 stopped，卡片无法送达；启动日志无崩溃痕迹，**原因未查明**（无正常关闭记录 → 判定为外部终止或崩溃）。
3. `claude --continue` 必须由用户在终端执行，无法从会话内部重启（进程模型正确）。

结论：功能链路此前有 200 单测与多轮人工 E2E，但「启用远程模式」这一操作流程缺少自检与运行态可观测性。

## 本次改动

### 1. serve 生命周期遥测（`bridge/serve_status.py`）

- `serve` 启动即写 `serve-status.json`（pid、started_at、state=running）。
- 每条能控制的退出路径写 stopped：`/shutdown`、Ctrl+C（clean=true）、异常（clean=false + reason）。
- 被强杀时文件停留在 running；下次启动写日志
  `[bridge] 上次 serve（pid …）没有记录正常退出…`，`doctor` 同步报告。

### 2. 就绪自检 `feishu-bridge doctor`（`bridge/doctor.py`）

检查项：凭证、白名单、群绑定、serve 健康、上次退出、模式、hooks、MCP、
原生 AskUserQuestion deny、autostart、近 24 小时发送失败。
输出 `ok/warn/fail`，有 fail 时退出码 1；`--json` 供脚本使用。

### 3. 启用流程加固

- `remote on` 在 autostart 关闭时提示（serve 退出不自愈），并提示 doctor。
- `ensure_serve` 等待从 10s 提到 25s（冷启动实测约 10s），子进程提前退出时立即返回失败，不再误报超时。

## 验证

本地：

- `pytest -q` → **224 passed**（新增 serve_status 6、doctor 14、serve_utils 2、autostart 1；评审与 QA 后补 5 个用例）。
- 真实环境：
  - `doctor` 全绿（autostart 一项警告，符合预期）。
  - 停止旧 serve → `remote on` 启动新 serve → `serve-status.json` 写入 pid。
  - `taskkill /F` 强杀 → 重启后 `serve.log` 出现「上次没有正常退出」记录；`doctor` 警告。
  - 修复 `ensure_serve` 后重跑 `remote on`，不再出现「10 秒内未就绪」误报。
- 真实卡片 E2E：`mcp__bridge__ask_user` 发卡 → 手机点选 → 回填「收到，链路正常」。

## 遗留

- serve 半路退出的**原始原因未查明**（旧版本无退出记录）。新遥测上线后若再发生，`serve-status.json` + `serve.log` 可定位到是崩溃还是被外部终止。
- autostart 默认关闭是有意为之；`doctor` 会持续提示，是否开启由用户决定。
