# 最终代码复审

- 日期：2026-12-14
- 基线：`origin/master` → `HEAD`（53 files, 5750 insertions）
- 结论：**CLEAN（0 Critical；1 个契约缺口已修复）**
- 测试：51 passed

## 发现与修复

1. **[INFORMATIONAL 8/10] `bridge/session_manager.py` — 控制面接受任意 permission_mode**
   `/sessions` 请求体里的 `permission_mode` 未校验，错误值会传给 SDK 并报错。
   修复：新增 `validate_permission_mode`，`SessionManager.start` 拒绝未知值；新增单测。

2. **[INFORMATIONAL 6/10] `scripts/c0_spike.py` 仍是长连接客户端**
   C0 验证代码保留；已加注释“不要与 bridge 同时运行”。不是缺陷，但误运行会造成回调分发问题。

3. **[INFORMATIONAL 5/10] `pending.json` 只增不减**
   已完成/过期记录不会自动清理；个人本机使用可接受，后续可加 7 天清理。

## EDGE-CASE AUDIT (inline)

| 场景 | 处理 |
|---|---|
| 缺少凭证 / 白名单为空 | 启动前明确报错 |
| 未知 permission_mode（控制面） | 新增校验，返回 400 |
| 非白名单点击 | 拒绝，pending 不变 |
| 双击 / Feishu 重试 | pending 首认领 + event 去重；重复点击刷新卡片 |
| 超时 | pending 标记 expired，卡片更新 |
| 超时与点击竞态 | 超时后检查已 claim 答案 |
| bridge 重启 | 启动时所有 open pending 标记 expired |
| 多会话 / 双群 | 已实测，pending 互不串线 |
| 表单/多选/单选+文本 | 已实测；空提交拒绝 |
| 卡片更新失败 | PATCH 重试一次，失败仅记录 |
| 状态卡发送失败 | 捕获，不中断回合 |
| 代码/密钥外发 | 代码块/密钥/截断过滤 + 单测 |
| 单实例 | `O_CREAT|O_EXCL` 原子锁；真实 Windows PID 测试 |

## Outside voice

- `gstack-outside-voice`：`OUTSIDE_STATUS: unavailable reason=runner_unavailable`（helper PATH 找不到 codex）。
- 直接 `codex exec`：300s 超时，未产出最终报告。
- 本次无外部第二意见；以上为 inline 复审。

## Gate edits

修复 1 个 INFORMATIONAL 契约缺口；无 CRITICAL；51 tests passed。
