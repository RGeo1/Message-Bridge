# C2 工程评审与实施计划

- 日期：2026-12-13
- 目标：C2（SDK / stream-json）架构
- 输入：`docs/designs/feishu-dev-bridge.md`、`docs/record/2026-12-13-c0.md`、`docs/record/2026-12-13-c1-killgate.md`、`docs/record/2026-12-13-c2-killgate.md`、`docs/decisions/2026-12-13-c2-stream-json.md`
- 评审方式：`/plan-eng-review` + Codex outside voice（`deepseek-v4-1-flash-261017`，read-only）

## Scope 记录

- 结构选择：**A 分包 bridge**（`config.py` / `feishu.py` / `sessions.py` / `router.py` / `idempotency.py` / `claude_host.py` / `main.py`）
- C1 的 resume 机制已废弃；C2 进入实现
- 每项目一个飞书群的决策不变
- 多 IM / 多 agent adapter 不在 C2 范围

## 发现

### Critical

1. **[CRITICAL 9/10] C1 的 `--resume` 机制不成立**
   `docs/designs/feishu-dev-bridge.md:68` 的 C1 方案被 kill-gate 证伪：`--resume` 拒绝接管运行中会话，`stop` 后 resume 丢失待决 tool call。已由 C2 决策取代。

2. **[RESOLVED 9/10] plan review 路径已验证**
   `ExitPlanMode` 走 `can_use_tool`，输入 `{plan, planFilePath}`；`Allow` 通过，`Deny` 触发模型修订并重试。卡片需展示截断/脱敏后的计划摘要，并限制修订轮数。

3. **[CRITICAL 8/10] 双击/重试去重不能靠 event_id**
   Feishu 两次点击是两个 `event_id`；回调超时也会重放同一 event。必须在执行前**原子认领 pending question**（CAS/文件锁），event_id 去重只是第二道防线。

### High

4. **[INFORMATIONAL 8/10] 状态目录不能放仓库**
   `.claude/pending-question.json` 可能含 prompt/session id，当前 `.gitignore` 未排除。改用 `%LOCALAPPDATA%\\feishu-dev-bridge\\`。

5. **[INFORMATIONAL 8/10] “不发代码/密钥”缺少强制**
   问题/权限文本可能含代码、路径、token。需要出站内容过滤（拒绝代码块、密钥模式、超长文本）并加测试。

6. **[INFORMATIONAL 7/10] 卡片能力需明确限制**
   C2 先只支持单选（2–3 选项）；多问题、多选、自由文本明确降级为本地回答，避免卡片模型与真实交互不匹配。

7. **[INFORMATIONAL 7/10] 回调必须先 ack 再更新卡片**
   `P2CardActionTriggerResponse` 内返回 toast/即时响应，卡片更新异步执行，避免 3 秒超时重试。

8. **[INFORMATIONAL 7/10] 会话生命周期与单实例**
   bridge 宿主 SDK 会话；需要单实例锁、子进程退出处理、bridge 重启后的 `resume` 策略。

### Medium

9. **[INFORMATIONAL 6/10] Windows headless 无 Bash**
   工具名是 `PowerShell`；`can_use_tool` 必须同时匹配 `Bash` 与 `PowerShell`，卡片展示需适配。
10. **[INFORMATIONAL 6/10] 依赖需进入主依赖**
    `pyproject.toml` 目前只有 `spike` extra；C2 需要 `claude-agent-sdk`、`lark-oapi` 作为主依赖。

## C2 实施计划

### 组件

| 文件 | 职责 |
|---|---|
| `bridge/config.py` | `.env` + `%LOCALAPPDATA%` 配置；项目根 → `chat_id`；白名单 |
| `bridge/feishu.py` | 长连接、发卡、回调、ack/更新卡片 |
| `bridge/claude_host.py` | `ClaudeSDKClient`、`can_use_tool`、`ask_user` MCP 工具、会话事件 |
| `bridge/sessions.py` | pending question（按 session + pending id）、原子认领、过期 |
| `bridge/router.py` | 权限/问题 → 卡片；点击 → allow/deny 或 tool result |
| `bridge/idempotency.py` | event_id 与 pending 认领的持久化 |
| `bridge/main.py` | CLI：`run` / `status` / `sessions`；单实例锁 |

### 数据流

```
Claude (SDK 子进程)
  ├─ can_use_tool(Bash/PowerShell) ──→ bridge ──→ 飞书权限卡 ──→ 点击 allow/deny
  └─ mcp__bridge__ask_user(question, options) ──→ bridge ──→ 飞书问题卡 ──→ 点击选项
                                                        └──→ tool result 返回 Claude
```

### 关键规则

1. 保留 `AskUserQuestion`；用 SDK `PreToolUse` hook 拦截并引导改用 `mcp__bridge__ask_user`（不禁用，避免破坏 gstack 技能）。
2. 先原子认领 pending，再回填；同一 pending 只执行一次。
3. 3 秒内 ack；卡片状态异步更新为已接受/已拒绝/已过期。
4. 出站过滤：拒绝代码块、疑似密钥、超长内容；失败则不发卡并记录。
5. 状态目录：`%LOCALAPPDATA%\\feishu-dev-bridge\\`；权限仅当前用户。
6. bridge 单实例；SDK 子进程退出时记录状态，重启后按需 `resume`。
7. plan review：`ExitPlanMode` 走 `can_use_tool`；卡片展示截断/脱敏后的计划摘要；拒绝时把评审意见放进 deny message，并限制修订轮数。

### 验收

- 权限：Claude 请求 PowerShell/Bash → 手机卡片 → 允许 → 命令执行；拒绝 → 命令不执行。
- 问题：Claude 调 `ask_user` → 手机卡片 → 点选 → 模型收到答案并继续。
- 双击/重放：只回填一次。
- 非白名单：拒绝且卡片更新。
- 出站过滤：含代码块/密钥的文本不发卡。
- bridge 停止：SDK 会话按策略停止或保留；下次可恢复。

## NOT in scope

- 多 IM / 多 agent adapter
- 多问题、多选、自由文本卡片
- 自动建群、成员管理
- 本地 TUI / Web 进度面板
- plan review 卡片（验证后再定）

## What already exists

- 飞书长连接、卡片发送、回调、`open_id` 白名单：C0 已验证，可直接复用。
- `claude-agent-sdk 0.2.193` 已安装；`can_use_tool`、`create_sdk_mcp_server`、`ask_user` 已验证。
- `scripts/c0_spike.py` 可作为 Feishu 传输参考，但不进入 bridge。

## Failure modes

| 路径 | 失败 | 处理 | 用户可见 |
|---|---|---|---|
| 权限卡 | 回调超时/重复 | 先 ack，pending 原子认领 | 卡片更新状态 |
| 问题卡 | bridge 崩溃 | pending 持久化，重启后可查 | 卡片“处理中/失败” |
| 出站过滤 | 误判正常文本 | 记录并降级为“请在本地查看” | 明确提示 |
| SDK 子进程 | 意外退出 | 记录 session_id，重启 resume | 状态卡 |
| 飞书断线 | 点击丢失 | 重连后补发/标记过期 | 卡片“已过期” |

## 并行化

Sequential implementation, no parallelization opportunity（单进程、共享状态；先打通一条端到端链路）。

## Implementation Tasks

- [x] **T1 (P1, human: ~2h / CC: ~15min)** — `bridge/config.py`：配置与项目→群映射、白名单、状态目录
- [x] **T2 (P1, human: ~4h / CC: ~30min)** — `bridge/feishu.py`：长连接 + 发卡 + 回调 + ack/更新
- [x] **T3 (P1, human: ~3h / CC: ~20min)** — `bridge/sessions.py` + `idempotency.py`：pending 原子认领、TTL、event 去重
- [x] **T4 (P1, human: ~4h / CC: ~30min)** — `bridge/claude_host.py`：SDK 会话、`can_use_tool`、`ask_user`、事件循环
- [x] **T5 (P1, human: ~3h / CC: ~20min)** — `bridge/router.py` + `main.py`：权限/问题路由、CLI、单实例
- [x] **T6 (P2, human: ~2h / CC: ~15min)** — 出站过滤 + 测试
- [x] **T7 (P2, human: ~2h / CC: ~15min)** — 单元/集成测试与 C0 payload fixture（19 个单测通过）
- [ ] **T8 (P1, human: ~1h / CC: ~10min)** — 手动端到端：权限允许/拒绝、ask_user、双击、断线（权限+ask_user 已过；双击/断线待测）
- [ ] **T9 (P1, human: ~2h / CC: ~15min)** — plan review 卡片：`ExitPlanMode` → 计划摘要卡（批准 / 拒绝），拒绝意见回传并限制轮数（已实现，待实点验证）

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | — | Scope & strategy | 0 | — | — |
| Outside Review | `/plan-eng-review` (Codex) | Independent 2nd opinion | 1 | completed | P0 + 8 findings |
| Eng Review | `/plan-eng-review` | Architecture & tests | 1 | issues_open | 10 findings |
| Design Review | — | UI/UX gaps | 0 | — | — |
| DX Review | — | Developer experience | 0 | — | — |

**OUTSIDE COVERAGE:** codex, plan-review, completed (`deepseek-v4-1-flash-261017`), P0 (C1 resume) + 8 findings; all High/Medium folded into the C2 plan above.

**VERDICT:** ENG ISSUES OPEN — C2 核心机制（权限、问题、plan review）已验证；3 个未决项在实现中确认；无 clean clearance。

**UNRESOLVED DECISIONS:**
- headless 模式下本机查看进度的形态（日志 / 本地只读视图）
- 多问题、多选、自由文本是否支持，或明确本地降级
- bridge 重启后的会话恢复策略（自动 resume / 标记中断）
