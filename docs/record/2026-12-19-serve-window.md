# 2026-12-19 serve 后台窗口：CREATE_NO_WINDOW 修复

## 背景

用户发现 `remote on` 之后弹出一个黑窗口（标题为 venv `python.exe` 路径），
询问原因。核实：

- 该窗口就是 `ensure_serve` 拉起的 `python -m bridge.main serve` 进程。
- 原实现使用 `DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP`（0x208），
  在 Windows 11 上仍产生了可见控制台窗口。
- 用户关闭窗口后 serve 随之退出，控制端口不可达，doctor 报 serve 未运行
  （serve-status.json 还停留在 running，属于强杀后的预期表现）。

## 改动

`bridge/serve_utils.py`：Windows 下改为
`CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP`（0x08000200），serve 无窗口后台运行。

## 验证

- `remote on` 后进程存在（`python -m bridge.main serve`），未见控制台窗口。
- `doctor`：serve 运行中、上次退出正常（仅 autostart 警告）。
- `pytest -q` → 247 passed。

## 备注

- MCP server（`bridge.main mcp`）由 Claude Code 自身拉起，窗口归属不在 bridge 控制范围。
- 若希望登录后自动恢复 serve，可 `feishu-bridge autostart on`（默认关闭）。
