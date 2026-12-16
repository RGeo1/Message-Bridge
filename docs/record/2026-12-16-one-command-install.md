# 一条命令安装 + 交互式初始化

- 日期：2026-12-16
- 结论：**PASS，PR #18 已合并**
- 分支：`feat/remote-command` → PR #18 → main `0850573`
- 测试：200 passed

## 流程

一条命令：

```powershell
irm https://raw.githubusercontent.com/RGeo1/Message-Bridge/main/install.ps1 | iex
```

1. `install.ps1` 检查 Python 3.14+，在 `%LOCALAPPDATA%\feishu-dev-bridge\venv` 建环境
2. 从 main 分支 zip 安装（发布后可改 wheel）
3. 运行 `feishu-bridge init`

`init` 向导：

1. 打印飞书自建应用创建步骤（机器人、权限、事件、发布）
2. 询问 App ID / App Secret（隐藏输入），调用 tenant_access_token 校验
3. 写入 `.env`（保留其他配置）
4. 询问项目绝对路径
5. 启动/确认 `serve`，开启 15 分钟配置模式
6. 提示拉机器人进群、@机器人 发项目路径；轮询等待白名单/绑定完成
7. 输出使用指南（命令、本地/远程模式、自启）

## 实现

- `bridge/init_wizard.py`：交互向导、凭证校验、`.env` 写入、setup 等待、使用指南
- `bridge/serve_utils.py`：`serve_healthy` / `ensure_serve`（remote/init 共用）
- `bridge/main.py`：`init` 子命令；`remote` 复用 serve_utils
- `install.ps1`：Windows 一键安装脚本
- `tests/test_init.py`：凭证校验、`.env` 保留其他键

## 测试

- `pytest -q` → 200 passed
- `init` 非交互输入时给出明确错误（不抛 traceback）
- PowerShell 脚本语法校验通过

## 注意

- 飞书控制台创建应用/权限/事件/发布仍是一次性手动操作，向导只给提示
- 一键脚本当前安装 main；正式发布后应改为下载 release wheel
- 自动校验只验证 App ID/Secret 可换 token，不验证事件/权限是否发布
