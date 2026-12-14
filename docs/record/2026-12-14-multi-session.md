# 多会话与优雅停止

- 日期：2026-12-14
- 结论：**PASS**
- 基线：`f064c90 fix(config): state whitelist wins over project .env`

## 实现

- `bridge serve`：一个飞书长连接，托管多个 Claude 会话
- `bridge start`：向本地 loopback 控制接口提交会话
- `bridge sessions`：列出会话
- `bridge stop`：优雅停止 serve
- `bridge/control.py`：127.0.0.1 HTTP 控制面，`control.json` 存端口 + token，`X-Bridge-Token` 校验
- `bridge/session_manager.py`：并发会话注册、显示名 `<项目> · <id前4位>`、完成/错误状态
- 单实例锁改为 `O_CREAT | O_EXCL` 原子创建，避免并发启动的 TOCTOU 竞态

## 验证

启动 `serve` 后提交两个会话：

| 会话 | 卡片 | 结果 |
|---|---|---|
| A `76d6` | `多会话 A：继续吗？` | `A_DONE` |
| B `1e3e` | `多会话 B：继续吗？` | `B_DONE` |

- 两张卡的 `session_id` 不同（`3ad8d9ac…` / `a9161336…`）
- 两次点击的 `message_id` / `pending_id` 不同，互不串线
- 卡片更新 1.485s / 0.882s
- `pending=0`
- `bridge stop` 返回 `{"ok": true}`，`control.json` 与 `bridge.lock` 自动清理，8765 端口释放
- 32 个单测通过（含控制面鉴权、原子锁、过期卡片）

## 说明 / 限制

- 本次两个会话在同一项目/同一群，靠卡片标题里的 `· 76d6` / `· 1e3e` 区分；**第二个飞书群未实测**（配置映射代码已支持）。
- 控制面只绑定 127.0.0.1，token 存放在状态目录，仅本机可用。
- `serve` 是常驻进程；停止用 `bridge stop` 或 Ctrl+C。
- 多选/自由文本、本地进度视图、开机自启仍未实现。
