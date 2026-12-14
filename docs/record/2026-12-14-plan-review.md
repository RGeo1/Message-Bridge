# Plan Review 实点验证

- 日期：2026-12-14
- 结论：**PASS**
- 环境：Claude Code 2.1.346，`claude-agent-sdk 0.2.193`，Windows 11
- 命令：`bridge.main run --permission-mode plan`

## 过程

1. 启动 plan 模式会话，任务：为新增 `QA_PLAN.md` 写 3 步计划并调用 `ExitPlanMode`。
2. bridge 发送计划卡（`kind=plan`）。
3. 用户点「批准」：
   - 卡片 **628ms** 更新为「已批准」。
4. 批准后模型继续执行：
   - Write 权限卡 → 用户「允许」→ 卡片 **782ms** 更新。
   - PowerShell 权限卡 → 用户「允许」→ 卡片 **848ms** 更新。
5. 结果：`QA_PLAN.md` 创建成功，内容 `plan ok`，模型回复 Done。

## 结论

- `ExitPlanMode` → 计划卡 → 批准 → 继续执行，全链路可用。
- 计划卡展示的是脱敏/截断后的计划文本。
- 拒绝路径在 C2 kill-gate 探针中验证过（deny 会触发模型修订）；本次未做实点拒绝。

## 新增

- `bridge.main run --permission-mode {default,plan,acceptEdits,bypassPermissions,dontAsk,auto}`，默认 `default`。

## 待验证

- 计划卡实点「拒绝」
- 非白名单账号实点
- 多项目/多会话
- bridge 重启恢复
