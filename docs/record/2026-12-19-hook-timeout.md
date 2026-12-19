# 2026-12-19 UserPromptSubmit hook 超时修复

## 现象

每次发消息终端出现：

```
UserPromptSubmit hook [python.exe -m bridge.main hook userpromptsubmit] timed out after 10s
Its output was discarded.
```

## 排查

- `curl http://127.0.0.1:8765/health` → 90ms，serve 正常。
- `feishu-bridge status`、`doctor` 等每个 CLI 请求 → 6-11s。
- 根因一：`urllib` 读取 Windows 系统代理（`http://127.0.0.1:7897`），
  loopback 请求也先走代理，约 10s 超时后才回退。
- 根因二：hook 命令是 `-m bridge.main hook ...`，导入 `bridge.main` 会连带导入
  `lark_oapi`、`claude_agent_sdk` 等（~6s）；而 UserPromptSubmit 的 hook
  timeout 只有 10s，正好在边缘。

## 改动

- `bridge/control.py`：控制面客户端使用 `ProxyHandler({})` opener，loopback 永不
  经过代理；`SessionManager` 改为 `TYPE_CHECKING` 导入。
- `bridge/hooks_install.py`：hook 入口改为 `-m bridge.hook <event>`（只导入
  config/control），UserPromptSubmit 超时 10 → 30s。
- 本项目 hooks 已重新安装。

## 验证

- `python -m bridge.hook userpromptsubmit`：0.42s（原来 10.8s）。
- `pytest -q` → 251 passed（新增 hook 入口断言）。
- 系统代理仍保留给真正的外网请求（飞书 API），只对 loopback 绕过。

## 备注

- `feishu-bridge` CLI（`doctor`/`status`）仍因 `bridge.main` 的 SDK 导入约 6s 启动；
  后续可做轻量 CLI 入口优化。
