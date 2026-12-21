# 2026-12-21 `/say` 目标忙碌提示

- 分支：`feat/say-busy-notice` → PR #35 → main `6b2af16`（已合并，CI green）

## 现象

本地会话正在执行时从飞书发 `/say`，bridge 立即回「已发送」，但本地没有任何
响应或提醒——因为消息进入了对方的消息队列，要等这一轮结束才处理。

## 改动

- `peer_session.will_queue(session)`：状态不是 `idle`（busy/shell/waiting）即视为
  会排队。
- `/say` 单会话路径：投递后若会排队，回复「它正在执行当前任务，消息已排队，
  等这一轮结束后处理」。
- 多会话选择卡点击投递：同样在通知与完成卡里注明「会话正在执行，消息已排队」。
- 测试：忙碌会话回复包含「正在执行」「排队」；`pytest -q` → 262 passed。

## 边界

- 状态来自 `~/.claude/sessions/<pid>.json`，是 Claude Code 自己维护的；
  bridge 只读，不改变排队行为。
- 排队中的消息仍由 Claude Code 在该轮结束后处理，bridge 无法插入到当前轮次。
