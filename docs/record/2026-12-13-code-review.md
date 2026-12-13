# Code Review：C2 最小闭环

- 日期：2026-12-13
- 目标：`bridge/`、`tests/`、`pyproject.toml`、`scripts/`、`docs/`、README/CLAUDE
- 方式：inline review + Codex outside voice（尝试；codex-cli helper 不在 PATH，直接调用超时 300s，记为 unavailable）
- 结果：**CLEAN（发现项均已修复；24 个单测通过）**

## 发现与修复

1. **[CRITICAL 9/10] `bridge/claude_host.py:356` — 工具结果被脱敏，篡改用户答案**
   `_tool_text` 对返回给模型的答案调用 `redact_text`，例如 `token=abc` 会变成 `token=[已脱敏]`。脱敏只应作用于发往飞书的内容。
   修复：返回原始答案。测试：`tests/test_actions.py::test_tool_result_keeps_the_users_exact_answer`。

2. **[INFORMATIONAL 8/10] `bridge/main.py:117` — 去重逻辑早于 pending 查询**
   Feishu 重试同一 event 时直接返回「已处理」，不刷新卡片，用户可能继续点旧卡片。
   修复：去重命中时查询 pending 并返回已处理卡片。测试：`test_duplicate_event_still_refreshes_the_card`。

3. **[INFORMATIONAL 7/10] `bridge/sessions.py:216` — 超时与点击的竞态**
   `wait_for` 超时取消 future 后，若点击恰好先 claim，宿主会按超时拒绝，但卡片可能显示已接受。
   修复：超时后检查 pending 是否已 claimed，有答案则返回该答案。

4. **[INFORMATIONAL 7/10] `bridge/claude_host.py:301` — 状态卡发送失败会中断回合**
   Feishu 故障时 `send_card` 异常会向上抛，导致 Claude 回合失败。
   修复：捕获并记录，不中断会话。

5. **[INFORMATIONAL 6/10] `bridge/router.py:97` — 重复的「取消」按钮**
   选项里已有「取消」时，附加按钮也叫「取消」，导致误点。
   修复：附加按钮改为「取消回答」。

6. **[INFORMATIONAL 6/10] `bridge/feishu.py:171` — 卡片更新 API 用错**
   `PUT update` 对 interactive 卡片报 `invalid msg_type`；改用 `PATCH /messages/:message_id`，并加一次重试与耗时日志。

7. **[INFORMATIONAL 6/10] 连接唯一性**
   多个长连接客户端（C0 遗留 + 重复 bridge）导致回调被分发到旧连接，表现为点击无反应。
   修复：结束旧进程；文档写入“同一飞书应用只能有一个长连接客户端”；bridge 启动时清理上一进程遗留 pending。

## EDGE-CASE AUDIT (inline)

| 场景 | 处理 | 覆盖 |
|---|---|---|
| 非白名单 open_id | 拒绝，pending 不变 | 单测 |
| 缺失 pending_id/choice | 返回错误 toast | 代码路径 |
| 双击同一卡片 | pending 原子认领，只有一次生效；第二次仅刷新卡片 | 单测 |
| Feishu 重试同一 event | event_id 去重；仍返回已处理卡片 | 单测 |
| 点击超时 | pending 标记 expired，宿主拒绝/超时 | 单测（超时） |
| 超时与点击竞态 | 超时后检查 claimed 答案 | 代码路径，未单测 |
| Feishu 更新失败 | PATCH 重试 1 次；失败仅记录 | 代码路径 |
| Feishu 状态卡发送失败 | 捕获，不中断回合 | 代码路径 |
| 进程崩溃/重启 | 启动时所有 open pending 标记 expired；锁文件 | 单测（expire_open） |
| 代码/密钥外发 | 代码块、密钥赋值、前缀、截断 | 单测 |
| 工具答案被篡改 | 返回原始答案 | 单测 |
| 多项目/多会话 | 单进程单会话；多会话未实现 | 文档标注 |

## Outside voice

- `gstack-outside-voice`：`OUTSIDE_STATUS: unavailable reason=runner_unavailable`（helper 的 PATH 找不到 codex）。
- 直接 `codex exec`：300s 超时（在 Windows shell 中执行 `rg`/PowerShell 失败，未产出最终报告）。
- 结论：本次无外部第二意见；上述发现来自 inline review。

## Gate edits

修复 1 个 CRITICAL + 3 个 INFORMATIONAL；剩余 0 CRITICAL。`pytest` 24 passed。
