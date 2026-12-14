# 本地进度视图

- 日期：2026-12-14
- 结论：**PASS**
- 基线：`65eeb44 docs: add new-project setup guide`

## 入口

```bash
# 最近事件（可过滤 session）
python -m bridge.main events --limit 30
python -m bridge.main events --session <session_id>

# 终端实时视图（Ctrl+C 退出）
python -m bridge.main watch
python -m bridge.main watch --interval 1 --events 15
```

## 行为

- `events`：读取状态目录 `events.jsonl` 的尾部，格式化时间/类型/项目/会话/摘要；不修改状态。
- `watch`：每秒刷新一次，显示 `serve` 中的会话表 + 最近事件；`serve` 未运行时显示提示，但仍展示本地事件。
- 不新增 Web 服务、不暴露端口；纯本地只读。

## 验证

- `events` 实测输出：
  ```
  16:04:36  card_sent   feishu-bridge-second  69962a0f  question om_x100b7ece7f
  16:07:31  result      feishu-bridge-second  69962a0f  SECOND_GROUP_DONE
  16:09:45  result      feishu-develop-bridge  73d01866  MAIN_GROUP_DONE
  ```
- 单测：`read_recent_events` 限流/过滤、`format_event` 错误标记、`format_sessions` 空/行。
- 37 tests passed。

## 说明

- 事件里的文本在写入时已按出站规则脱敏；本视图只读本地文件。
- 会话表来自 loopback 控制面；`watch` 需要 `serve` 运行才能显示会话，事件不受影响。
