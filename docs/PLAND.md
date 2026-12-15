# Feishu Dev Bridge — 总执行计划与阶段记录

> 本文件是项目的**唯一总计划**：当前阶段、已完成里程碑、后续路线和关键结果都记录在这里。
> 每次阶段推进、发版、重要决策或 PR 合并后必须更新本文件（见 CLAUDE.md 约束）。

最后更新：2026-12-15

## 1. 项目目标

把 Claude Code 的待决输入（权限、问题、计划审阅）接到飞书卡片上，让人不在电脑前也能用手机推进开发；bridge 不可用时退化为普通交互式开发。

## 2. 当前状态

| 项 | 值 |
|---|---|
| 当前版本 | 0.1.0（多问题卡在 Unreleased） |
| 分支 | `main` |
| HEAD | `ed75052` Merge pull request #2 |
| CI | green（pytest 55 tests，PR 45s / main 41s） |
| 本地测试 | 55 passed |
| 工作区 | clean |
| 运行形态 | `bridge serve` 常驻；手机飞书卡片交互 |
| 当前阶段 | 0.2.0 远程控制补全：Phase D 多问题卡已完成；Phase A/B/C 未开始 |

## 3. 阶段记录

| 日期 | 阶段 | 结果 | 记录 |
|---|---|---|---|
| 2026-12-12 | 设计（office-hours） | 选定飞书自建应用 + 长连接 + 卡片；分 C0/C1/C2 | `docs/designs/feishu-dev-bridge.md` |
| 2026-12-13 | C0 可行性 | PASS：发卡、长连接回调、`open_id` 白名单 | `docs/record/2026-12-13-c0.md` |
| 2026-12-13 | C1 kill-gate | FAIL：`--resume` 不能接管运行中会话；C1 废弃 | `docs/record/2026-12-13-c1-killgate.md` |
| 2026-12-13 | C2 kill-gate | PASS：SDK 宿主 + `can_use_tool` + `ask_user` + stream-json | `docs/record/2026-12-13-c2-killgate.md` |
| 2026-12-13 | C2 最小闭环 | PASS：问题卡/权限卡点选回填、卡片更新 | `docs/record/2026-12-13-c2-e2e.md` |
| 2026-12-14 | KILL 线 10 连测 | PASS：10/10 <15s，avg 4.01s | `docs/record/2026-12-14-kill-line-10x.md` |
| 2026-12-14 | 计划审阅 | PASS：批准→继续；拒绝→修订→批准 | `docs/record/2026-12-14-plan-review.md` |
| 2026-12-14 | 多会话 + 双群 | PASS：每项目一群，会话互不串线 | `docs/record/2026-12-14-multi-session.md`、`2026-12-14-two-groups.md` |
| 2026-12-14 | 安装/自启/本地视图 | PASS：editable 安装、autostart on/off、events/watch | `2026-12-14-install.md`、`2026-12-14-autostart.md`、`2026-12-14-local-view.md` |
| 2026-12-14 | 全量回归 | PASS：5 种 ask_user 模式 + 权限 + 计划链路 | `docs/record/2026-12-14-full-regression.md` |
| 2026-12-14 | 0.1.0 发布 | PR #1 合并到 main；CI 建立 | `CHANGELOG.md`、PR #1 |
| 2026-12-15 | 多问题卡 | PASS：一卡多题、单选/多选混用、一次提交；PR #2 合并 | `docs/record/2026-12-15-multi-question.md`、`docs/plans/2026-12-15-multi-question-plan.md` |

## 4. 已完成能力（0.1.0 + Unreleased）

- 飞书自建应用 + 长连接卡片回调 + `open_id` 白名单
- 权限卡（允许/拒绝）
- 问题卡：单选、多选、纯文本、单选+文本、多选+文本
- 多问题卡：一卡多题，单选/多选混用，一次提交
- 计划卡：批准/拒绝，拒绝触发修订
- 多会话 `serve` + loopback 控制面（start/sessions/stop）
- 每项目一个飞书群（项目根 → `chat_id`）
- 超时、双击去重、断线重连、重启旧卡
- KILL 线 10/10 <15s
- 本地进度 `events` / `watch`
- 可选 Windows 开机自启（默认关闭）
- `feishu-bridge` CLI（editable 安装）
- GitHub Actions pytest

## 5. 后续路线

### 0.2.0 — 远程控制补全

| Phase | 内容 | 状态 |
|---|---|---|
| A | 手机 @机器人 `/run <任务>` 发起新会话；需订阅 `im.message.receive_v1` 与群 @消息权限 | 未开始（下一步 kill-gate） |
| B | 手机看进度：启动卡 + 节流进度卡 + 完成卡；配置 `progress_mode`/间隔 | 未开始 |
| C | 手机 `/stop <id>` 中断会话 | 未开始 |
| D | 多问题卡 | 已完成（2026-12-15） |

### 0.3.0 — 分发

- wheel 构建与安装验证
- 可选发布到包索引/私有源

### 0.4.0 — 多 IM / 多 agent（按需）

- `ChannelAdapter`：企业微信 / Slack / Telegram
- `AgentAdapter`：Codex / Antigravity / DSH 等（需状态事件 + 可编程续跑）
- 个人微信无官方 bot API，不做

## 6. 决策与约束

- 传输：长连接为主；HTTP 回调 + 穿透仅退路。
- 同一飞书应用只能有一个长连接客户端。
- 每项目一个飞书群。
- 发往飞书只含阶段/文件名/摘要/选项/会话标识；不含代码正文、diff、密钥。
- bridge 只监听 loopback；操作人 `open_id` 白名单。
- bridge 不可用时退化为普通交互式开发。

## 7. 维护规则

- 每次阶段推进、发版、重要决策、PR 合并后更新本文件。
- 阶段结果必须能指向 `docs/record/` 中的记录或 PR/commit。
- 更新“当前状态”的 HEAD、CI、测试数、分支/工作区。
- 新增/完成 Phase 时同步更新第 5 节路线的状态。
