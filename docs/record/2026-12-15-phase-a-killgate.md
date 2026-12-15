# 0.2.0 Phase A Kill-gate

- 日期：2026-12-15
- 结论：**PASS**
- 分支：`feat/phase-a-message-entry`
- 基线：`main` @ `6ede1b1`

## 目标

验证飞书长连接能收到群 @机器人 消息（`im.message.receive_v1`），且事件含路由与白名单所需字段。

## 控制台操作

1. 事件与回调 → 事件配置：订阅 `im.message.receive_v1`（长连接）。
2. 权限管理：开通群聊 @机器人 消息读取权限。
3. 创建并发布应用版本。
4. bridge 以 `BRIDGE_DEBUG_EVENTS=1` 启动，只保留一个 `serve`。

## 收到的真实事件

```
[feishu] message event=c15ef21f0dec293aa940f9a333b963be
chat=oc_92bc1a2f749ec0cd6d2f9b37c8af9f30 chat_type=group
sender=ou_656c670dae1d98e8ea1ea22d0e7884dd sender_type=user
msg=om_x100b7d2424b118b8b4ab4b66947b98f type=text len=26
content={"text":"@_user_1  /help"}
mentions=[{'key': '@_user_1', 'name': 'Bridge',
           'open_id': 'ou_77d9102b5b7166284326c1ff22338120',
           'mentioned_type': 'bot'}]
```

## 判据核对

| 字段 | 结果 |
|---|---|
| `chat_id` | ✅ 与项目映射一致 |
| 发送人 `open_id` | ✅ 在白名单内 |
| `message_id` | ✅ 存在 |
| 文本 | ✅ 含 `@_user_1` 占位符与命令 |
| mentions | ✅ `mentioned_type=bot` |
| `chat_type` | ✅ `group` |

## 实现备注

- `bridge/feishu.py` 注册 `register_p2_im_message_receive_v1`，只做归一化后交给 worker 线程。
- 事件日志默认打印摘要；`BRIDGE_DEBUG_EVENTS=1` 才打印正文（仅本地）。
- mention 的 `mentioned_type=bot` 可作为“确实 @ 了机器人”的判据。
- 长连接启动即接入（17:07:15），无需公网 IP。
