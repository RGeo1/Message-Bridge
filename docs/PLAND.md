# Feishu Dev Bridge — 总执行计划与阶段记录

> 本文件是项目的**唯一总计划**：初始方案、已完成阶段、当前状态、后续版本路线、决策、风险和维护规则都记录在这里。
> 每次阶段推进、发版、重要决策或 PR 合并后必须更新本文件（约束见 CLAUDE.md）。

最后更新：2026-12-19
当前版本：0.4.4（已发布，tag `v0.4.4`，GitHub Release 含 wheel/sdist）
当前分支：`main` @ `60c7e8c`

---

## 1. 项目愿景

把 Claude Code 的待决输入（权限、问题、计划审阅）接到飞书卡片上，让人不在电脑前也能用手机推进开发；bridge 不可用时退化为普通交互式开发。

**核心场景**：电脑上的 Claude Code 在跑项目 → 卡在权限/问题/计划 → 手机飞书收到卡片 → 点选 → Claude 继续跑。

**不追求**：云端托管开发、把代码发到飞书、替代 IDE、团队协作平台。

---

## 2. 范围与非目标

### 范围内（当前与规划）

- 飞书自建应用机器人 + 交互卡片
- Claude Code 权限 / 问题 / 计划审阅
- 多会话、多项目、每项目一群
- 手机发起任务、查看进度、停止任务（0.2.0）
- 本地安装与可分发 wheel（0.3.0）
- 其他 IM / 其他 coding agent 适配（0.5.0 / 0.6.0，按需）

### 非目标

- 个人微信机器人（无官方 API，不做）
- 把代码正文、diff、密钥发到飞书
- 在飞书里完整编辑代码
- 多租户/企业级权限系统（个人工具优先）

---

## 3. 初始方案与路线演进

### 3.1 三条候选路线（2026-12-12）

| 路线 | 内容 | 结论 |
|---|---|---|
| A | Claude 官方 Remote Control / `--bg` + 手机 SSH | 兜底，不采用 |
| B | 飞书单向通知 + 人回来处理 | KILL 后降级方案 |
| C | 飞书自建应用 + 交互卡片 + 本地桥接 | **选定** |

### 3.2 C 的分段

- **C0**：验证飞书自建应用能否发卡片、长连接能否收回调、回调是否含操作人 `open_id`。
- **C1**：hooks 推状态 + `claude --resume <id> -p "<answer>"` 续跑。
- **C2**：headless + stream-json + 权限回调，bridge 直接宿主 Claude 会话。

### 3.3 关键转折

1. **C0 通过（2026-12-13）**：长连接、卡片、`open_id` 可用。
2. **C1 失败（2026-12-13）**：`--resume` 不能接管运行中的会话；`stop` 后 resume 丢失待决 tool call。C1 废弃。
3. **C2 采用（2026-12-13）**：`claude-agent-sdk` 宿主会话；`can_use_tool` 处理权限；自定义 MCP `ask_user` 处理问题；`ExitPlanMode` 处理计划。
4. **每项目一群（2026-12-13）**：多项目靠 `chat_id` 路由。
5. **多问题卡（2026-12-15）**：一次 `ask_user` 多题、一次提交；每题可加自由补充，补充与选项互斥（文本优先）。

---

## 4. 当前状态快照

| 项 | 值 |
|---|---|
| 当前版本 | 0.4.4（已发布；tag `v0.4.4`） |
| 分支 / HEAD | `main` @ `60c7e8c` |
| 远程 | `origin/main` 同步；`v0.4.4` 已推送 |
| CI | green（PR #30：pytest 34s + build 31s） |
| 本地测试 | 278 passed |
| 工作区 | 同步状态文档更新，待提交 |
| 已合并 PR | #1（0.1.0）、#2（多问题卡）、#3（每题自由补充）、#4（场景覆盖）、#5（输入保留）、#6（Phase A）、#7（Phase B）、#8（Phase C）、#9（Card 2.0）、#10（0.2.0 发版）、#11（帮助卡）、#12（群内初始化）、#13（0.3.0 分发）、#14（新用户文档）、#15（一条命令配置）、#16（0.3.1 发版）、#17（本地会话接入）、#18（一条命令安装/切换）、#19（0.4.0 发版）、#20（文档同步）、#21（远程就绪检查）、#22（0.4.1 发版）、#23（卡片截断修复）、#24（结束回复完整展示）、#25（`/run` 会话边界）、#26（0.4.2 发版）、#27（`/say` 注入本地会话）、#28（0.4.3 发版）、#29（问题卡上下文）、#30（0.4.4 发版）、#31（选项说明）、#32（绑定后一键开启）、#33（`/say` 多会话选择）、#34（破坏性命令远程确认）、#35（`/say` 忙碌提示）、#36（pid 标识 + `/btw` 提示）、#37（`/takeover` 接管 + MCP 瘦身）、#38（`/continue` 继续会话）、#39（当前会话模型 + 完整上下文）、#40（接管先校验后终止） |
| 运行形态 | `bridge serve` + Card 2.0 + 群内初始化 + 本地会话 local/remote 模式 + 一条命令安装/切换 + 自适应进度 + `doctor` 就绪自检 + serve 退出遥测 |
| 当前阶段 | 0.4.1 已发布（`doctor` 就绪自检 + serve 退出遥测）；之后按需 0.5.0 多 IM（暂不开发） |

### 4.1 恢复上下文（重置会话后从这里开始）

- **0.3.0 已发布**：PR #13 合并（`e61e490`），tag `v0.3.0`，GitHub Release 含 wheel/sdist。
- **0.3.1 已发布**：PR #16 合并（`a88440c`），tag `v0.3.1`，GitHub Release 含 wheel/sdist。
- **本地 Claude Code 会话接入**（hooks + MCP + local/remote 模式）已合并（PR #17）并真实 E2E；原生 plan 弹窗不可远程（已记录）。
- **评审修复**：本地 hooks 只接受显式项目映射，未绑定项目不再回退默认群（`explicit_chat_id_for`）。
- **一条命令切换**：`feishu-bridge remote on|off|toggle|status` 自动安装 hooks、确保 serve、切换模式。
- **一条命令安装**：`install.ps1` + `feishu-bridge init` 交互向导（凭证校验、`.env`、启动 serve、等待群绑定、使用指南）；已合并（PR #18）。
- 测试基线：`pytest -q` → 224 passed；CI 同时跑 build job。
- 配置模式：15 分钟、单操作人、首个 @bot 发送者自动加入白名单，首个绑定完成后结束；跨进程状态已修复。
- **0.4.0 已发布**：PR #19 合并（`ce55723`），tag `v0.4.0`，GitHub Release 含 wheel/sdist。
- **远程就绪检查与 serve 可靠性（2026-12-16）**：`feishu-bridge doctor` 就绪自检、`serve-status.json` 退出遥测、`remote on` autostart 提示、`ensure_serve` 等待 25s 且子进程早退立即失败；真实强杀/重启验证通过。记录见 `docs/record/2026-12-16-remote-readiness.md`。
- **0.4.1 已发布**：PR #22 合并（`0e3369d`），tag `v0.4.1`，GitHub Release 含 wheel/sdist。
- **卡片截断修复（2026-12-17，PR #23 已合并）**：选项 40→100、问题 500→2000、多问题标题 300→2000、下拉 60→100、计划 1200→3000；截断提示改为「已截断，完整内容见本地会话」；选择 toast 20→80；新增 5 个测试（229 passed）。记录见 `docs/record/2026-12-17-card-truncation.md`。
- **结束回复完整展示（2026-12-17，PR #24 已合并）**：Stop 事件去掉 300 字符硬切；≤1500 字符全文进结束卡片，更长则卡片提示并按 ~3500 字符分条发文本消息；全文仅密钥脱敏、代码保留（CLAUDE.md 约束新增例外）；新增 3 个测试（232 passed）。记录见 `docs/record/2026-12-17-full-reply.md`。
- **`/run` 会话边界澄清（2026-12-17，PR #25 已合并）**：`/run` 明确创建独立新会话；本地会话活跃时先提示确认，需 `/run --force` 才提交；帮助文案说明「远程可回答待决输入、不能注入新指令」；新增 3 个测试（235 passed）。记录见 `docs/record/2026-12-17-run-session-boundary.md`。
- **0.4.2 已发布**：PR #26 合并（`00ada46`），tag `v0.4.2`，GitHub Release 含 wheel/sdist。
- **Review（`v0.4.1..main`）**：1 CRITICAL（5 题×2000 字卡片 42KB 超飞书 30KB 上限）→ 已修为总预算 5000 字符（实测 27.6KB）；修复分条丢换行与 `--force` 前缀误判；238 tests。
- **QA（2026-12-17）**：7 项功能探针全过（doctor/hooks/无效输入/回归/卡片大小/分条无损/控制面）；限制：`/run` 确认未做真实群消息 E2E。报告在 `C:\Users\Geo\.gstack\qa-reports\run-20261217T0730Z\`。
- **0.4.3 已发布**：PR #28 合并（`6e12e0c`），tag `v0.4.3`，GitHub Release 含 wheel/sdist。
- **`/say` 注入当前本地会话（2026-12-17，PR #27 已合并）**：通过 Claude Code 内部会话登记 `~/.claude/sessions/<pid>.json` + 认证管道注入用户消息，让正在跑的本地会话继续执行；失败明确报错、不静默改开新会话；244 tests。记录见 `docs/record/2026-12-17-say-inject.md`。
- **远程高危发布（2026-12-17 评估，暂缓）**：Remote Control 需 claude.ai 账号（用户无）；CI 自动发版 workflow 与 bridge `/release` 固定执行器两种方案已评估，用户决定暂不实现。当前边界：常规发版飞书可完成，高危动作需本地终端本人确认。
- **Review/QA（2026-12-17，上下文功能）**：`/review` 发现 1 CRITICAL——1500 字上下文叠加 5000 字问题预算使最坏卡片 32,123 bytes 超飞书 30KB；已修复（预算扣除 context，最坏 27,623 bytes）并补回归测试。`/qa` 5 项探针全过（247 tests、卡片尺寸/顺序、doctor、hooks、控制面）；限制：卡片未真实发送、MCP schema 需重启会话。
- **问题卡上下文（2026-12-17，PR #29 已合并）**：`ask_user` 新增 `context` 参数，卡片在问题上方渲染「上下文」，远程选择不再缺失判断依据；hook 指令强制携带；246 tests。记录见 `docs/record/2026-12-17-ask-context.md`。
- **serve 隐藏窗口（2026-12-19，随 0.4.4 发布）**：`ensure_serve` 由 `DETACHED_PROCESS` 改为 `CREATE_NO_WINDOW`，后台 serve 不再弹出控制台窗口（此前关闭该窗口会连带杀掉 serve）。247 tests。记录见 `docs/record/2026-12-19-serve-window.md`。
- **选项说明（2026-12-19，PR #31 已合并）**：`ask_user` 新增 `option_descriptions`（与 options 对齐），卡片渲染编号「选项说明」块并与按钮/下拉编号对应；多问题每题支持 `descriptions`；hook 指令要求必填；预算为说明行预留空间（最坏 28,779 bytes）。250 tests。记录见 `docs/record/2026-12-19-option-descriptions.md`。
- **Hook 超时修复（2026-12-19，待提交）**：loopback 客户端绕过系统代理（此前每个请求回退 ~10s）、hook 入口改为 `bridge.hook`（不导入 SDK 栈，~0.4s）、UserPromptSubmit 超时 10→30s；251 tests。记录见 `docs/record/2026-12-19-hook-timeout.md`。
- **绑定后一键开启远程（2026-12-19，PR #32 已合并）**：项目绑定完成卡在未装 hooks 时显示「开启远程模式 / 稍后」；点击后自动装 hooks、切 remote、确保 serve，并提示重启项目会话；253 tests。记录见 `docs/record/2026-12-19-enable-remote-card.md`。
- **README 精简（2026-12-19）**：重写为「安装 → 建应用 → init → 绑定并一键开启 → 重启会话 → 日常使用」的顺序手册，约 170 行；历史方案与细节仍见 PLAND/design/record。
- **`/say` 多会话选择（2026-12-19，PR #33 已合并）**：同一项目 ≥2 个活跃本地会话时先发选择卡（名称/状态/最近活动，编号对应按钮），点击后投递；单会话保持直接发送；258 tests。记录见 `docs/record/2026-12-19-say-multi-session.md`。
- **破坏性命令远程确认（2026-12-19，PR #34 已合并）**：remote 模式关闭 gstack `destructive_guard`（local 恢复），由 bridge PreToolUse 匹配 `git push --force/--delete`、`reset --hard`、`rm -rf`、`Remove-Item -Recurse -Force` 等并发飞书卡（auto 模式也生效）；261 tests。记录见 `docs/record/2026-12-19-destructive-remote.md`。
- **`/say` 忙碌提示（2026-12-21，PR #35 已合并）**：投递时检查会话状态，非 idle（执行中/终端/等待）时明确回复「消息已排队，等当前任务结束后处理」，并提示电脑前可用 `/btw` 旁问；选择卡投递同样提示；263 tests。记录见 `docs/record/2026-12-21-say-busy-notice.md`。
- **`/say` 会话标识改 pid（2026-12-21，PR #36 已合并）**：同一会话被两个进程 `claude -c` 续开时 sessionId 相同，选择卡会指错进程；改为按 pid 标识，标签追加 pid；263 tests。
- **`/takeover` 接管同一对话（2026-12-21，PR #37 已合并）**：结束空闲本地会话进程，bridge 用 `resume=<session-id>` 托管同一对话继续执行，权限/计划走飞书卡；确认卡警告本地窗口关闭，`--pid` 多会话选择；268 tests。记录见 `docs/record/2026-12-21-takeover.md`。
- **MCP 启动瘦身（2026-12-21）**：`.mcp.json` 由 `-m bridge.main mcp` 改为 `-m bridge.mcp_server`，启动 6.5s→1.6s，避免握手超时；需重新安装 hooks 并重启会话。
- **`/continue` 继续已结束会话（2026-12-21，PR #38 已合并）**：按短 id 找到本群已完成的 bridge 会话，用 `resume=<session-id>` 继续同一对话；执行中的拒绝；271 tests。记录见 `docs/record/2026-12-21-takeover.md`。
- **`/run` 守卫与序号选择（2026-12-21，待提交）**：`/run` 的"本地会话活跃"改为读取实时会话登记（内存 hook 状态可能陈旧，曾出现 `/run` 说有会话、`/say` 说没有）；`/sessions` 增加序号，`/continue` 支持用序号；274 tests。
- **远程会话交互重设计（2026-12-21，PR #39 已合并）**：每个群有「当前会话」；`/continue <任务>` 不再需要 id（`/c` 别名），`/switch <序号>` 切换，`/sessions` 分托管（序号+★当前）与本地（pid/状态）两段，`/stop` 默认停当前；`/run` 守卫改用实时登记；276 tests。记录见 `docs/record/2026-12-21-session-ux.md`。
- **卡片上下文上限提升（2026-12-21，待提交）**：问题卡 context 1500→3000 字符，hook 指令要求放完整方案/表格而非摘要；最坏卡片 27,566 bytes；276 tests。
- **Review/QA v0.4.4..main（2026-12-21，PR #40）**：接管改为先校验再终止（防止误杀本地会话）；`/say` 按 busy/shell 区分文案；278 tests；QA 4 探针全过。
- **下一步（按需）**：0.5.0 多 IM / 0.6.0 多 agent；多 IM 暂不开发；无紧急任务。
- 安装：GitHub Release 的 `feishu_develop_bridge-0.4.1-py3-none-any.whl`，需要 Python 3.14+。
- 关键记录：`docs/record/2026-12-16-in-chat-onboarding.md`；`2026-12-15-help-discovery.md`；`2026-12-15-card-v2-ui.md`。
- Phase B 关键文件：`bridge/progress.py`（自适应与偏好）、`bridge/activity.py`（本机空闲）、`bridge/claude_host.py`（进度钩子）、`bridge/message_handler.py`（`/progress`）、`docs/plans/2026-12-15-0.2.0-phase-b-plan.md`。
- 进度卡行为：E2E 记录 `docs/record/2026-12-15-phase-b-e2e.md`；首个里程碑立即发送，之后 milestones 模式 10s 防抖。

---

## 5. 已完成阶段（详细）

| 日期 | 阶段 | 目标 | 结果 | 证据 |
|---|---|---|---|---|
| 2026-12-12 | 设计 | 选路线、拆 C0/C1/C2 | 选定 C | `docs/designs/feishu-dev-bridge.md` |
| 2026-12-13 | C0 | 发卡、长连接回调、`open_id` | PASS | `docs/record/2026-12-13-c0.md` |
| 2026-12-13 | C1 kill-gate | `--resume` 能否接管阻塞会话 | FAIL，C1 废弃 | `docs/record/2026-12-13-c1-killgate.md` |
| 2026-12-13 | C2 kill-gate | SDK 宿主、权限、问题、stream-json | PASS | `docs/record/2026-12-13-c2-killgate.md` |
| 2026-12-13 | C2 MVP | 问题卡/权限卡点选回填 | PASS | `docs/record/2026-12-13-c2-e2e.md` |
| 2026-12-13 | 代码评审 + QA | 发现并修复关键问题 | PASS | `2026-12-13-code-review.md`、`2026-12-13-qa.md` |
| 2026-12-14 | KILL 线 | 10 次连续卡片往返 <15s | PASS：10/10，avg 4.01s | `2026-12-14-kill-line-10x.md` |
| 2026-12-14 | 计划审阅 | 批准/拒绝/修订 | PASS | `2026-12-14-plan-review.md` |
| 2026-12-14 | 多会话 | 一个 bridge 托管多个会话 | PASS | `2026-12-14-multi-session.md` |
| 2026-12-14 | 每项目一群 | 双群路由 | PASS | `2026-12-14-two-groups.md` |
| 2026-12-14 | 白名单/超时/双击/重启 | 安全与可靠性 | PASS | 记录与单测 |
| 2026-12-14 | 本地安装 | editable + `feishu-bridge` | PASS | `2026-12-14-install.md` |
| 2026-12-14 | 开机自启 | `autostart on/off/status` | PASS，默认关闭 | `2026-12-14-autostart.md` |
| 2026-12-14 | 本地进度 | `events` / `watch` | PASS | `2026-12-14-local-view.md` |
| 2026-12-14 | 全量回归 | 5 种 ask_user + 权限 + 计划 | PASS | `2026-12-14-full-regression.md` |
| 2026-12-14 | 0.1.0 发布 | PR #1 合并；CI 建立 | 完成 | PR #1、`CHANGELOG.md` |
| 2026-12-15 | 多问题卡 | 一卡多题、单选/多选、一次提交 | PASS | `2026-12-15-multi-question.md`、PR #2 |
| 2026-12-15 | 每题自由补充 | 选项与补充互斥（文本优先）、多输入框表单 | PASS | 同上记录、PR #3 |
| 2026-12-15 | 多问题场景覆盖 | 一卡四题混合、重复提交幂等、5 题/5 选项限制 | PASS | 同上记录、PR #4 |
| 2026-12-15 | 自由文本输入保留 | 下拉 + 输入 + 一次提交；修复按钮 action 清空输入 | PASS | 同上记录、PR #5 |
| 2026-12-15 | 手动全量回归 | 5 种 ask_user + 多问题卡 + 权限允许/拒绝 + 计划三次审阅 + 双群路由 | PASS | `2026-12-15-manual-regression.md` |
| 2026-12-15 | Phase A kill-gate | 长连接收到 `im.message.receive_v1`，字段齐全 | PASS | `2026-12-15-phase-a-killgate.md` |
| 2026-12-15 | Phase A E2E | 群 @机器人 `/run` → 会话 → 卡片 → 点选 → 完成 | PASS | `2026-12-15-phase-a-e2e.md` |
| 2026-12-15 | Phase B E2E | 自适应进度：启动/里程碑/完成、偏好持久化、off/reset | PASS | `2026-12-15-phase-b-e2e.md` |
| 2026-12-15 | Phase C E2E | `/stop` 中途停止、停止按钮、pending 收尾、回归 | PASS | `2026-12-15-phase-c-e2e.md` |
| 2026-12-15 | Card 2.0 视觉重构 | 原生布局、整宽按钮、表单 message_id 反查、真实点选 | PASS | `2026-12-15-card-v2-ui.md` |
| 2026-12-15 | 0.2.0 发版 | bump 0.1.0 → 0.2.0、CHANGELOG、tag | PASS，PR #10 + `v0.2.0` | `CHANGELOG.md` |
| 2026-12-15 | 命令可发现性 | 帮助卡、别名、未知命令兜底、入群欢迎 | PASS，PR #11（150 tests） | `2026-12-15-help-discovery.md` |
| 2026-12-16 | 群内初始化 | 发目录即绑定、初始化卡、扫描兜底、旧群失效自动解绑 | PASS，PR #12（173 tests） | `2026-12-16-in-chat-onboarding.md` |
| 2026-12-16 | 0.3.0 分发 | wheel/sdist、干净 venv 安装、CI build、autostart wheel 修复 | PASS，PR #13 + `v0.3.0` Release | `2026-12-16-0.3.0-release.md` |
| 2026-12-16 | 新用户文档 | 飞书应用/凭证/open_id/群初始化/命令快速开始 | PASS，PR #14 | README「新用户快速开始」 |
| 2026-12-16 | 一条命令配置 | `feishu-bridge setup` + `/feishu-setup`，自动白名单与绑定 | PASS，PR #15，真实群 E2E（185 tests） | `docs/record/2026-12-16-one-command-setup.md` |
| 2026-12-16 | 0.3.1 发版 | 将一条命令配置打入 wheel/sdist | PASS，PR #16 + `v0.3.1` Release | `2026-12-16-0.3.1-release.md` |
| 2026-12-16 | 本地会话接入 | hooks/MCP、local/remote 模式、严格远程 | PASS，PR #17（196 tests） | `2026-12-16-local-session-modes.md` |
| 2026-12-16 | 一条命令切换 | `remote on/off` 自动安装、启动 serve、切换模式 | 实现完成（197 tests） | 同记录 |
| 2026-12-16 | 一条命令安装 | `install.ps1` + `feishu-bridge init` 交互向导 | PASS，PR #18（200 tests） | `docs/record/2026-12-16-one-command-install.md` |
| 2026-12-16 | 0.4.0 发版 | 本地会话接入 + 一条命令安装/切换 | PASS，PR #19 + `v0.4.0` Release | `2026-12-16-0.4.0-release.md` |
| 2026-12-16 | 远程就绪检查 | `doctor` 自检、serve 退出遥测、`ensure_serve` 等待修复、真实强杀验证 | PASS（224 tests） | `docs/record/2026-12-16-remote-readiness.md` |
| 2026-12-17 | 0.4.1 发版 | `doctor` 自检与 serve 退出遥测进入 wheel | PASS，PR #22 + `v0.4.1` Release | `2026-12-17-0.4.1-release.md` |
| 2026-12-17 | 0.4.2 发版 | 卡片上下文、完整回复、`/run` 边界、QA 修复 | PASS，PR #26 + `v0.4.2` Release | `2026-12-17-0.4.2-release.md` |
| 2026-12-17 | 0.4.3 发版 | `/say` 注入当前本地会话 | PASS，PR #28 + `v0.4.3` Release | `2026-12-17-0.4.3-release.md` |
| 2026-12-19 | 0.4.4 发版 | 问题卡上下文 + 隐藏 serve 窗口 | PASS，PR #30 + `v0.4.4` Release | `2026-12-19-0.4.4-release.md` |

---

## 6. 版本规划总览

| 版本 | 主题 | 内容 | 状态 |
|---|---|---|---|
| 0.1.0 | 可用的远程 HITL | 权限/问题/计划、多会话、双群、自启、本地进度、CI | ✅ 已发布 |
| 0.1.x | 多问题卡 | 一卡多题、单选/多选混用、每题自由补充（下拉+输入，与选项互斥）、混合场景覆盖、一次提交 | 并入 0.2.0（不发 0.1.1） |
| 0.2.0 | 完整远程控制 | 手机发起任务、手机看进度、手机停止、Card 2.0 | ✅ 已发布 |
| 0.3.0 | 分发 | wheel/sdist、干净环境安装、GitHub Release | ✅ 已发布 |
| 0.3.1 | 一条命令配置 | `feishu-bridge setup` + `/feishu-setup` 进入 wheel | ✅ 已发布 |
| 0.4.0 | 本地会话接入 | hooks/MCP、local/remote、`remote on/off`、`init`/install.ps1 | ✅ 已发布 |
| 0.4.1 | 远程就绪 | `doctor` 就绪自检、serve 退出遥测、`ensure_serve` 修复 | ✅ 已发布 |
| 0.4.2 | 消息完整性 | 卡片上下文上限、结束回复全文、`/run` 会话边界 | ✅ 已发布 |
| 0.4.3 | 本地会话注入 | `/say` 远程让当前本地会话继续执行 | ✅ 已发布 |
| 0.4.4 | 决策可用性 | 问题卡上下文、serve 无窗口后台 | ✅ 已发布 |
| 0.5.0 | 多 IM | ChannelAdapter；企业微信/Slack/Telegram | 按需（暂不开发） |
| 0.6.0 | 多 agent | AgentAdapter；Codex/Antigravity/DSH 等 | 按需 |
| 0.7.0 | 团队/增强 | 多用户、权限、队列、附件等 | 可选 |

---

## 7. 0.2.0 — 完整远程控制（详细）

### Phase A · 手机发起任务（已完成并合并，PR #6）

**目标**：在项目群 @机器人 发命令即可开新会话。

1. **飞书侧 kill-gate（先验证，不写业务代码）**
   - 订阅事件 `im.message.receive_v1`
   - 权限：群聊 @机器人 消息读取（如 `im:message.group_at_msg:readonly`，以控制台实际项为准）
   - 发布版本，验证长连接能收到 @消息，含 `chat_id`、发送人 `open_id`、消息文本、`message_id`
   - 失败则停止该路线，评估替代
2. **消息入口**
   - `FeishuTransport` 注册消息事件处理，忽略机器人自己/非 @ 消息
   - 发送人 `open_id` 白名单；`message_id` 去重
   - 按 `chat_id` 反查项目根（`project root → chat_id` 的反向映射）
3. **命令**
   - `/run <任务>`：`SessionManager.submit`，回「已提交」卡
   - `/sessions`：列出当前会话
   - `/stop <短 id>`：停止（依赖 Phase C）
   - `/help`：命令说明
4. **错误与边界**
   - 未配置的项目群、空任务、超长任务、非白名单、重复消息
5. **验收**
   - 手机 @机器人 `/run 实现 X` → 新会话启动 → 手机收到已提交卡
   - `/sessions` 可见；非白名单/未配置群被拒绝
   - 单测 + 真实飞书 E2E

### Phase B · 手机看进度（已完成并合并，PR #7）

1. 配置（均可选）：
   - `progress_mode = auto | milestones | interval | off`（默认 `auto`）
   - `progress_style = compact | detailed`
   - `progress_interval_s`（60）、`progress_active_idle_s`（120）、
     `progress_min_gap_s`（60）、`progress_max_gap_s`（600）
2. `auto`：仅当本机键鼠空闲 ≥ `progress_active_idle_s` 且距上次进度 ≥ 当前间隔时发；
   间隔按“无手机交互的发送次数”×1.5 退避，点卡/发消息后重置。**不按固定频率。**
3. `milestones`：事件驱动，首个里程碑立即发，之后 10s 防抖。
4. `interval`：固定间隔；`off`：不发启动/进度，完成/出错状态卡保留。
5. 卡片：启动、运行中（状态/耗时/工具名与文件名摘要，不含代码）、完成/出错。
6. 偏好：`/progress` 切换模式/风格并写入 `progress-prefs.json`，重启后保留；
   `/progress reset` 回到 config 默认。
7. 验收：真实 E2E PASS（`2026-12-15-phase-b-e2e.md`）；120 tests。

### Phase C · 手机停止（已完成并合并，PR #8）

1. `SessionManager.stop(session_id)`：完整 id 或唯一前缀；取消 asyncio 任务并标记 `stopped`；幂等。
2. 启动卡/进度卡「停止」按钮；`/stop <短 id>`；控制面 `POST /stop`；CLI `stop-session`。
3. 停止时把该会话 open pending 标为 `stopped` 并更新卡片为「已停止」；不产生后续进度/完成卡。
4. `on_session_id` 回写，运行中 `/sessions` 可见 SDK session id。
5. 重启：内存会话不存在，旧 pending 由 `expire_open()` 标为过期，不补发停止卡。
6. 验收：E2E PASS（`2026-12-15-phase-c-e2e.md`）；135 tests。

### Phase D · 多问题卡（已完成）

- 一卡最多 5 题、每题最多 5 选项
- 单选/多选混用；全部答完一次提交
- 见 `2026-12-15-multi-question.md`

---

## 8. 0.3.0 — 分发与打包（详细）

### 目标

从“仓库 + editable 安装”升级为可分发、可版本化安装。

### 工作项

1. **构建**
   - `uv build` 生成 wheel + sdist
   - 校验 `[project]`、`[project.scripts]`、`pyproject` 版本
2. **干净环境验证**
   - 新建临时 venv，安装 wheel（不依赖仓库源码）
   - 运行 `feishu-bridge --help`、`status`、`autostart status`
   - 至少验证 Windows；条件允许再验证 Linux
3. **版本与发布**
   - 版本 bump（如 0.2.0 → 0.3.0），CHANGELOG 对应条目
   - 打 tag、GitHub Release 附件（wheel/sdist）
   - 可选：发布到 PyPI 或私有源（需要凭证，单独决策）
4. **安装入口**
   - 文档：`pip install feishu_bridge-0.3.0-py3-none-any.whl`
   - 检查 `autostart` 在安装形态下仍指向正确的 Python/入口
5. **验收**
   - 新机器：安装 wheel → 配置 → `serve` → 手机卡片可用
   - 卸载/升级不破坏状态目录

### 风险

- 依赖 `claude-agent-sdk`/`lark-oapi` 的版本兼容
- Python 3.14 门槛较高；如需兼容更低版本，需单独评估
- 发布凭证与包名占用

---

## 9. 0.5.0 — 多 IM 适配（详细）

### 目标

把“飞书传输”抽象成 `ChannelAdapter`，支持企业微信/Slack/Telegram 等。

### 设计

- 接口：`send_card`、`update_card`、`on_action`、`start/stop`
- 统一卡片模型：标题、正文、选项、表单；各渠道做能力映射
- 配置：每渠道独立凭证；项目 → 渠道/群映射
- 现有飞书实现作为第一个 adapter，行为不变

### 渠道评估

| 渠道 | 可行性 | 说明 |
|---|---|---|
| 飞书 | ✅ 已有 | 长连接 + 交互卡片 |
| 企业微信 | ✅ 可行 | 自建应用 + 回调 + 模板卡片 |
| Slack | ✅ 可行 | Bot + Interactive Components + Socket Mode |
| Telegram | ✅ 可行 | Bot API + inline keyboard；webhook 或 polling |
| 个人微信 | ❌ 不做 | 无官方 bot API，封号风险 |

### 验收

- 第二个渠道可完成“发问题卡 → 点击 → 回填”
- 渠道故障不影响其他渠道
- 各渠道单测 + 至少一个真实 E2E

---

## 10. 0.6.0 — 多 coding agent 适配（按需）

### 前提

被适配的 agent 必须同时具备：

1. **状态事件**：停下/需要输入时通知外部（hook、回调、事件流）
2. **可编程续跑**：外部能把选择回填（resume、stdin JSON、API/SDK）

缺一就只能做单向通知。

### 设计

- `AgentAdapter`：`session_key`、`status_event`、`resume(session_id, answer)`
- Claude Code 为第一个 adapter；其他 agent 逐个验证
- 候选：Codex、Antigravity、DSH 等（能力未知，需实测）
- 不满足条件时降级为“只推通知”

### 验收

- 至少一个非 Claude agent 完成“问题 → 点击 → 继续”
- 不满足条件的 agent 明确标记为“仅通知”

---

## 11. 长期 Backlog（可选）

- 本地 Web 面板（用户已明确暂不做）
- 自定义卡片主题/品牌
- 多用户/团队权限
- 离线队列与补偿
- 卡片附件/截图
- 语音输入（远期）

---

## 12. 决策日志

| 日期 | 决策 | 记录 |
|---|---|---|
| 2026-12-12 | 选 Approach C（飞书自建应用 + 卡片 + 桥接） | `docs/designs/feishu-dev-bridge.md` |
| 2026-12-13 | 传输用长连接；HTTP 穿透仅退路 | C0 记录 |
| 2026-12-13 | C1 废弃，改 C2（SDK 宿主） | `docs/decisions/2026-12-13-c2-stream-json.md` |
| 2026-12-13 | 每项目一个飞书群 | `docs/decisions/2026-12-13-project-per-group.md` |
| 2026-12-13 | `AskUserQuestion` 保留，PreToolUse 重定向到 `ask_user` | C2 记录 |
| 2026-12-14 | state 配置白名单优先于项目 `.env` | QA/记录 |
| 2026-12-14 | 同一飞书应用只能一个长连接客户端 | C2 E2E 记录 |
| 2026-12-14 | 多会话 `serve` + loopback 控制面 | `2026-12-14-multi-session.md` |
| 2026-12-14 | 开机自启可选、默认关闭 | `2026-12-14-autostart.md` |
| 2026-12-15 | 多问题卡：一卡多题、一次提交 | `2026-12-15-multi-question.md` |
| 2026-12-15 | 每题自由补充与选项互斥（文本优先） | `2026-12-15-multi-question.md`、PR #3 |
| 2026-12-15 | 带自由文本的题改表单下拉+输入（按钮 action 会清空输入） | `2026-12-15-multi-question.md`、PR #5 |
| 2026-12-15 | Web 面板暂不做 | 用户决定 |
| 2026-12-15 | Phase A 消息入口用长连接，kill-gate 通过 | `2026-12-15-phase-a-killgate.md` |
| 2026-12-15 | `/stop` 留到 Phase C，Phase A 只做 `/run`、`/sessions`、`/help` | Phase A 计划 |
| 2026-12-15 | 进度不按固定频率：默认 auto，本机空闲门控 + 退避 + `/progress` 偏好记忆 | `2026-12-15-phase-b-e2e.md` |
| 2026-12-15 | 停止为立即取消任务，不做优雅 interrupt；pending 卡片更新为已停止 | `2026-12-15-phase-c-e2e.md` |
| 2026-12-15 | 用户反馈卡片交互与视觉需要打磨；优先于 0.2.0 发版 | 用户反馈 |
| 2026-12-15 | 卡片迁移 Card 2.0；表单提交按 card message_id 反查 pending | `2026-12-15-card-v2-ui.md` |
| 2026-12-15 | `ask_user` 子 schema 补 `allow_free_text`；REST 发送加一次重试 | 同上 |
| 2026-12-16 | 群内初始化：动态绑定写 bindings.json；扫描兜底 bot_added；旧群失效自动解绑 | `2026-12-16-in-chat-onboarding.md` |
| 2026-12-16 | 0.3.0 起提供 wheel/sdist；版本单一来源 `bridge.__version__`；GitHub Release | `2026-12-16-0.3.0-release.md` |
| 2026-12-16 | 本地会话用 local/remote 模式；原生弹窗无法双向同步 | `2026-12-16-local-session-modes.md` |
| 2026-12-15 | 多问题卡并入 0.2.0，不单独发 0.1.1 | 本次规划 |

---

## 13. 质量与发布流程

- **测试**：pytest（当前 200）；新增行为必须加测试；CI 每次 push/PR 跑 pytest + build。
- **评审**：`/review`、`/qa`；关键阶段做真实飞书 E2E。
- **发布**：feature branch → PR → CI green → merge → 更新 PLAND/CHANGELOG → 可选 tag。
- **安全**：`.env` 不入库；飞书只发摘要/选项；`open_id` 白名单；控制面 loopback + token。
- **KILL 线**：卡片往返 10 次 <15s；否则降级单向通知。

---

## 14. 记录索引

- 设计：`docs/designs/feishu-dev-bridge.md`
- 决策：`docs/decisions/`
- 计划：`docs/plans/`
- 阶段记录：`docs/record/`（按日期）
- 变更日志：`CHANGELOG.md`
- 使用/新增项目：`README.md`

---

## 15. 风险

| 风险 | 影响 | 缓解 |
|---|---|---|
| SDK 初始化偶发超时 | 会话起不来 | 重试；最小 SDK 探针排障；监控 |
| 飞书权限/审核 | Phase A 无法接消息 | 先做 kill-gate，失败降级 |
| 长连接只能一个客户端 | 回调被旧连接吞掉 | 文档约束 + 单实例锁 |
| headless 工作流 | 本机无 TUI | `events/watch` 只读视图 |
| 多 IM API 差异 | 适配成本高 | ChannelAdapter + 逐渠道验证 |
| 其他 agent 无续跑能力 | 只能单向通知 | AgentAdapter 前置检查 |

---

## 16. 维护规则

1. 每次阶段推进、发版、重要决策、PR 合并后更新本文件。
2. “当前状态”必须更新 HEAD、CI、测试数、分支/工作区。
3. 每个阶段结果必须指向 `docs/record/` 记录或 PR/commit。
4. 完成/新增 Phase 时更新版本规划与路线状态。
5. 新的长期决策写入决策日志，并在 `docs/decisions/` 留 ADR。
