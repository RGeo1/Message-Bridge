# 开机自启（可选）

- 日期：2026-12-14
- 结论：**PASS（默认关闭，可随时开关）**
- 平台：Windows（其他平台明确报错）

## 入口

```bash
python -m bridge.main autostart on --project <项目根>
python -m bridge.main autostart status
python -m bridge.main autostart off
```

## 行为

`on` 创建两个文件：

- `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\feishu-bridge.vbs`
  （隐藏窗口启动）
- `%LOCALAPPDATA%\feishu-dev-bridge\serve-autostart.cmd`
  （`cd` 到项目根，`pythonw -m bridge.main serve`，日志追加到
  `%LOCALAPPDATA%\feishu-dev-bridge\serve.log`）

`off` 删除上述两个文件；`status` 只读检查。

## 验证

- `on` → 两个文件存在，`status=enabled=true`
- `off` → 两个文件删除，`status=enabled=false`
- 测试后保持 **off**，不默认开启

## 注意

- 仅 Windows；其他平台 `autostart` 会报错。
- 登录时若已有 serve 在跑，单实例锁会让新进程退出，不会重复连接。
- 日志在 `%LOCALAPPDATA%\feishu-dev-bridge\serve.log`。
- 自启只启动 `serve`；具体会话仍用 `bridge.main start` 提交。
