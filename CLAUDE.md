# Feishu Dev Bridge

个人开发工具：把 Claude Code 的待决输入接到飞书卡片上。设计见 `docs/designs/feishu-dev-bridge.md`。

## 当前阶段

**0.2.0 已发布**（2026-12-15；0.1.0 于 2026-12-14 发布）。**0.2.0 Phase D 多问题卡已完成**（2026-12-15，单卡多问题、单选/多选混用、每题自由补充与选项互斥、表单下拉+输入一次提交）。**0.2.0 Phase A 已完成并合并（2026-12-15，PR #6，CI green）**：`im.message.receive_v1` kill-gate 通过，群 @机器人 支持 `/run`、`/sessions`、`/help`；`/stop` 留到 Phase C。计划见 `docs/plans/2026-12-15-0.2.0-phase-a-plan.md`，记录见 `docs/record/2026-12-15-phase-a-*.md`。

**0.2.0 Phase B 已完成并合并（2026-12-15，PR #7，CI green）**：自适应进度卡（默认 `auto`：本机空闲门控 + 退避；`milestones` / `interval` / `off`），`/progress` 偏好持久化。计划见 `docs/plans/2026-12-15-0.2.0-phase-b-plan.md`，记录见 `docs/record/2026-12-15-phase-b-e2e.md`。

**0.2.0 Phase C 已完成并合并（2026-12-15，PR #8，CI green）**：`/stop <短 id>`、启动/进度卡「停止」按钮、控制面 `POST /stop`、CLI `stop-session`；停止后会话 `stopped`、open pending 卡片收尾。135 tests，E2E PASS。计划见 `docs/plans/2026-12-15-0.2.0-phase-c-plan.md`，记录见 `docs/record/2026-12-15-phase-c-e2e.md`。

**UI 视觉重构已完成并合并（2026-12-15，PR #9）**：卡片迁移到飞书 **Card 2.0**（原生 header 副标题、`column_set` 字段网格、整宽按钮、原生表单）；表单提交按 card message_id 反查 pending；修复 `ask_user` 子 schema 缺少 `allow_free_text`；REST 发送加一次重试。138 tests，真实点选 E2E PASS。记录见 `docs/record/2026-12-15-card-v2-ui.md`。

**0.2.0 已发布（2026-12-15，PR #10，tag `v0.2.0`）**：bump 0.1.0 → 0.2.0，CHANGELOG 归档。**命令可发现性已完成并合并（2026-12-16，PR #11）**：`/help` 帮助卡、别名、未知命令/纯文本自动回帮助、`/help <命令>`、入群欢迎（需订阅 `im.chat.member.bot.added_v1`）。150 tests。记录见 `docs/record/2026-12-15-help-discovery.md`。

**群内初始化已完成并合并（2026-12-16，PR #12）**：新群自动发初始化卡，填项目目录即绑定（无需重启）；`/bind`、`/rebind`；扫描兜底飞书不投递 bot_added 的建群方式；旧群解散后自动释放绑定。173 tests，真实流程 E2E 通过。记录见 `docs/record/2026-12-16-in-chat-onboarding.md`。

**0.3.0 已发布（2026-12-16，PR #13，tag `v0.3.0`）**：wheel/sdist + GitHub Release；版本单一来源 `bridge.__version__`；CI 增加 build job；autostart 支持 wheel 安装。174 tests。

**新用户文档（2026-12-16，PR #14）**：README 增加飞书应用创建、凭证、`open_id` 发现、群内初始化、命令快速开始；白名单为空不再阻止启动，未授权回复会带 `open_id`。

**一条命令配置已完成并合并（2026-12-16，PR #15，E2E PASS）**：`feishu-bridge setup` / Claude Code `/feishu-setup` 开启 15 分钟配置模式；首个 @bot 发送者自动加入白名单，首次绑定完成即结束配置并继续 serve；`setup-status` 可查进度。真实群绑定/`/rebind` 已验证。185 tests。

**0.3.1 已发布（2026-12-16，PR #16，tag `v0.3.1`）**：wheel/sdist 包含一条命令配置；185 tests。

**本地 Claude Code 会话接入已完成并合并（2026-12-16，PR #17，E2E PASS）**：`hooks install` + `mcp`；`mode local` 原生弹窗、不发飞书；`mode remote` 权限/问题/进度走飞书，严格远程禁用原生 AskUserQuestion（切换需重启/continue）。原生 plan 弹窗无法远程，用 MCP“批准/修改”或 `/run`。196 tests。

**一条命令切换与安装已完成并合并（2026-12-16，PR #18）**：`feishu-bridge remote on|off|toggle|status` 自动安装 hooks、确保 serve、切换本地/远程模式；`install.ps1` + `feishu-bridge init` 交互向导（凭证校验、`.env`、启动 serve、等待群绑定、使用指南）。200 tests。

**0.4.0 已发布（2026-12-16，PR #19，tag `v0.4.0`）**：本地会话接入、`remote on/off`、`install.ps1` + `init` 进入 wheel；200 tests。

**远程就绪检查已完成（2026-12-16）**：`feishu-bridge doctor` 就绪自检、`serve-status.json` 退出遥测、`remote on` autostart 提示、`ensure_serve` 等待 25s 且子进程早退立即失败；真实强杀/重启验证。224 tests。记录见 `docs/record/2026-12-16-remote-readiness.md`。

**0.4.1 已发布（2026-12-17，PR #22，tag `v0.4.1`）**：`doctor` 自检与 serve 退出遥测进入 wheel；224 tests。记录见 `docs/record/2026-12-17-0.4.1-release.md`。

**消息完整性改进已完成并合并（2026-12-17，PR #23–#25）**：卡片上下文上限提升、会话结束回复全文发送（长回复分条）、`/run` 明确独立新会话并在本地会话活跃时要求 `--force`；Review 修复卡片 30KB 超限与分条换行丢失。238 tests。

**0.4.2 已发布（2026-12-17，PR #26，tag `v0.4.2`）**：消息完整性改进（卡片上下文、完整回复、`/run` 边界、QA 修复）进入 wheel；238 tests。记录见 `docs/record/2026-12-17-0.4.2-release.md`。

**`/say` 注入当前本地会话（2026-12-17，PR #27 已合并）**：通过 Claude Code 内部会话登记与认证管道把消息注入正在运行的本地会话；失败明确报错；244 tests。记录见 `docs/record/2026-12-17-say-inject.md`。

**0.4.3 已发布（2026-12-17，PR #28，tag `v0.4.3`）**：`/say` 进入 wheel；244 tests。记录见 `docs/record/2026-12-17-0.4.3-release.md`。

**问题卡上下文（2026-12-17，PR #29 已合并）**：`ask_user` 新增 `context` 参数，卡片问题上方渲染「上下文」块（1500 字符），远程选择不再缺失依据；hooks 指令要求必须携带；246 tests。记录见 `docs/record/2026-12-17-ask-context.md`。

**0.4.4 已发布（2026-12-19，PR #30，tag `v0.4.4`）**：问题卡上下文（`ask_user` context）与隐藏 serve 窗口进入 wheel；247 tests。记录见 `docs/record/2026-12-19-0.4.4-release.md`。

**选项说明（2026-12-19，PR #31 已合并）**：`ask_user` 新增 `option_descriptions`，卡片渲染编号「选项说明」块；多问题支持每题说明；hooks 指令要求必填；250 tests。记录见 `docs/record/2026-12-19-option-descriptions.md`。

**绑定后一键开启远程（2026-12-19，PR #32 已合并）**：绑定完成卡在未装 hooks 时提供「开启远程模式」按钮，点击自动安装 hooks、切 remote、确保 serve；253 tests。记录见 `docs/record/2026-12-19-enable-remote-card.md`。

**`/say` 多会话选择（2026-12-19，PR #33 已合并）**：同一项目有 ≥2 个活跃本地会话时先发选择卡（名称/状态/最近活动，编号对应），点击后投递；258 tests。记录见 `docs/record/2026-12-19-say-multi-session.md`。

**破坏性命令远程确认（2026-12-19，PR #34 已合并）**：remote 模式关闭 gstack `destructive_guard` 并由 bridge 发飞书确认卡（local 恢复守卫）；261 tests。记录见 `docs/record/2026-12-19-destructive-remote.md`。

**`/say` 忙碌提示（2026-12-21，PR #35 已合并）**：目标会话非 idle 时明确回复「消息已排队，等当前任务结束后处理」；262 tests。记录见 `docs/record/2026-12-21-say-busy-notice.md`。

**`/say` pid 标识与 `/btw` 提示（2026-12-21，PR #36 已合并）**：选择卡按 pid 标识会话（同 sessionId 不同进程可区分），忙碌提示追加 `/btw` 旁问建议；263 tests。更新记录：`docs/record/2026-12-19-say-multi-session.md`、`2026-12-21-say-busy-notice.md`。

**`/takeover` 接管同一对话（2026-12-21，PR #37 已合并）**：空闲本地会话确认后结束进程，bridge 用 `resume=<session-id>` 托管同一对话，权限/计划走飞书卡；MCP 入口改为 `-m bridge.mcp_server`（6.5s→1.6s，修复握手超时）；268 tests。记录见 `docs/record/2026-12-21-takeover.md`。

**`/continue` 继续已结束会话（2026-12-21，PR #38 已合并）**：按短 id 恢复本群已结束的 bridge 会话（同一对话），执行中拒绝；271 tests。形成 `/takeover → 执行 → /continue → 本地接回` 的完整闭环。记录见 `docs/record/2026-12-21-takeover.md`。

**当前会话模型与完整上下文（2026-12-21，PR #39 已合并）**：每个群有当前会话，`/continue <任务>` 免 id（`/c`）、`/switch <序号>`、`/sessions` 双段、`/stop` 默认当前；context 上限 3000 字符并要求完整方案；276 tests。记录见 `docs/record/2026-12-21-session-ux.md`。

**接管安全修复（2026-12-21，PR #40 已合并）**：`/takeover` 先校验（manager、群绑定、session_id、空闲）再终止本地进程；`/say` 按 busy/shell 区分文案；278 tests。Review/QA（v0.4.4..main）4 探针全过。

**下一步（按需）：0.5.0 多 IM（暂不开发）/ 0.6.0 多 agent**。详见 `docs/PLAND.md` 4.1。

C0 已通过（2026-12-13）：自建应用 + 长连接可接收 `card.action.trigger` 回调，回调含操作人 `open_id`，白名单校验有效。记录见 `docs/record/2026-12-13-c0.md`。

**C1 kill-gate 失败（2026-12-13）**：`claude --resume` 拒绝接管仍在运行的会话（阻塞或空闲都一样），`stop` 后 resume 会丢失待决 tool call。C1 已废弃。

**C2 最小闭环已实现并跑通（2026-12-13）**：`bridge/` 使用 `claude-agent-sdk` 宿主会话；`can_use_tool` 处理权限与 `ExitPlanMode`；自定义 `mcp__bridge__ask_user` 处理问题；`AskUserQuestion` 保留并用 PreToolUse hook 重定向。问题卡/权限卡已可点选回填，卡片状态会更新。**KILL 线 10 连测通过（2026-12-14，10/10 <15s，avg 4.01s）**；**plan review 实点通过（2026-12-14）**；**多会话 serve + loopback 控制面 + 优雅停止通过（2026-12-14）**；**双群路由通过（2026-12-14）**；**可选开机自启通过（默认关闭）**；**本地进度视图通过（2026-12-14，`events` / `watch`）**。非白名单拒绝、超时、双击、重启旧卡均已验证。见 `docs/record/` 下对应日期的记录。单选/多选/自由文本及组合（单选+文本、多选+文本）已实点通过（2026-12-14）；本地 editable 安装已通过（`feishu-bridge` 可在任意目录运行）。可分发打包未做。

选定方案：飞书自建应用 + 交互卡片 + 本地桥接，传输方式确定为**长连接（WebSocket）**；HTTP 回调 + 内网穿透仅作退路。分 C0 / C1 / C2 三段落地，详见 README「方案与阶段」与 `docs/plans/2026-12-12-c0-plan.md`。

## KILL 线

2026-12-19 前，若「Claude 停下 → 卡片送达 → 点选 → 续跑」无法连续 10 次 < 15 秒，或卡片回调无法在无公网 IP 下到达本地进程，则降级为单向通知（Approach B）+ SSH/Remote Control 兜底。**已于 2026-12-14 通过（10/10，avg 4.01s）。**

## 约束

- **必须及时维护 `docs/PLAND.md`**：每次阶段推进、发版、重要决策或 PR 合并后，更新总执行计划与阶段记录，并同步 `docs/record/`；不得只写记录而漏更新 PLAND。
- 个人工具，不依赖 GR_Worktable 仓库的任何代码。
- 发往飞书的内容只含：阶段、文件名/摘要、选项、会话标识；不含代码正文、diff、密钥、环境变量。
  例外（2026-12-17 起）：**会话结束的完整回复**全文发送（含代码原文，仅密钥脱敏），长回复按条切分；权限卡与进度卡仍只发摘要。
- bridge 只监听 loopback；飞书操作人必须通过 `open_id` 白名单校验。
- **同一个飞书应用同时只能有一个长连接客户端**；启动 bridge 前必须停止 C0 spike 等旧监听进程，否则回调会被分发到旧连接（表现为点击无反应）。
- bridge 不可用时，Claude Code 必须能按普通交互模式继续工作。

## 验证顺序

1. C0：发卡片 → 点按钮 → 本地收到回调（含操作人 `open_id`）— 已完成（2026-12-13）
2. C1：hooks 推送状态 + `claude --resume <id> -p "<answer>"` 续跑（每项目一个飞书群）
3. C2（按需）：headless + stream-json + 权限回调

## 文档

- 总执行计划与阶段记录：`docs/PLAND.md`（必须及时更新）
- 使用与新增项目：README「使用 / 新增项目」
- 设计：`docs/designs/feishu-dev-bridge.md`
- C0 执行计划：`docs/plans/2026-12-12-c0-plan.md`
- 决策：`docs/decisions/`（每项目一个飞书群，见 2026-12-13）
- 记录：`docs/record/`（每个阶段一份，日期命名）
