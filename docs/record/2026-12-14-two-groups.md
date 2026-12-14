# 双群路由验证（每项目一群）

- 日期：2026-12-14
- 结论：**PASS**
- 基线：`a8e7d28 feat: opt-in Windows autostart`

## 配置

| 项目根 | 飞书群 | chat_id |
|---|---|---|
| `E:\项目\Python项目\feishu-develop-bridge` | 飞书Bridge Project | `oc_92bc…` |
| `E:\项目\Python项目\feishu-bridge-second` | Bridge测试群1 | `oc_0cb7…` |

第二个项目是一个空的测试目录，仅用于验证路由。

## 过程

1. 启动 `bridge serve`。
2. 同时提交两个会话：
   - 主项目：问题「主项目会话：继续吗？」
   - 第二项目：问题「第二项目会话：继续吗？」
3. 通过 `GET /im/v1/messages/:message_id` 核对卡片所在群：
   - 主项目卡 → `oc_92bc…`
   - 第二项目卡 → `oc_0cb7…`
4. 用户分别在两个群点击选项。

## 结果

| 会话 | 结果 | 卡片更新 |
|---|---|---|
| `feishu-develop-bridge · 2396` | `MAIN_GROUP_DONE` | 711ms |
| `feishu-bridge-second · 7e62` | `SECOND_GROUP_DONE` | 718ms |

- 两个会话的 `session_id` 不同（`73d01866…` / `69962a0f…`）
- 两次点击的 `message_id` / `pending_id` 不同，互不串线
- `pending=0`
- `bridge stop` 返回 `{"ok": true}`，control.json / lock 清理

## 结论

每项目一群的路由成立：会话按项目根映射到对应 `chat_id`，卡片进入各自群，点击回填到各自会话。
