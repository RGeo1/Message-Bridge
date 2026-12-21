# 2026-12-21 远程会话交互重设计：当前会话

- 分支：`feat/session-ux` → PR #39 → main `02eb1f8`（已合并，CI green）

## 背景

`/continue` 必须带随机 id、`/sessions` 只列托管会话（显示"本群暂无会话"）、
`/run` 与 `/say` 对"本地会话是否活跃"给出矛盾结果。用户要求整体规划。

## 设计

每个项目群有**当前会话**；命令默认作用于它：

| 命令 | 行为 |
|---|---|
| `/run <任务>` | 新托管会话，并设为当前 |
| `/takeover <任务>` | 接管空闲本地会话，并设为当前 |
| `/continue <任务>` | 继续当前会话（不需要 id；`/c` 别名） |
| `/switch <序号>` | 切换当前会话（序号来自 `/sessions`） |
| `/sessions` | 托管会话（序号、★当前）+ 本地会话（pid/状态） |
| `/stop [序号]` | 默认停当前会话 |

## 改动

- `SessionManager`：按 chat 维护 current（start 时更新；`current()` /
  `set_current()`；记录被裁剪时回退到该群最新记录）
- `/continue` 不再解析 id，取 `manager.current(chat_id)`；无当前会话时提示先
  `/run` 或 `/takeover`；执行中拒绝
- 新增 `/switch`（序号或短 id 前缀，/sessions 序号最近 10 个）
- `/sessions` 双段输出；`/stop` 无参数时停当前
- `/run` 的本地会话判断改为读取实时登记，避免陈旧 hook 状态
- 帮助卡、README、CHANGELOG、PLAND 同步
- 测试：无当前会话引导、继续当前、switch 后继续、/stop 当前、/sessions 两段与
  ★标记、序号编号；276 passed

## 补充：完整上下文

问题卡 context 上限 1500→3000 字符；hook 指令改为要求放完整方案/对照表，
不再接受只给摘要。最坏卡片（5 题 × 2500 字 + 3000 字上下文）27,566 bytes。

## 边界

- "当前会话"只在本群内有效；不同群各自独立
- 执行中的会话不能 `/continue`；先 `/stop` 或等结束
- 本地 TUI 会话不属于托管会话，只在 `/sessions` 第二段展示
