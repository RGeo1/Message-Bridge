# Feishu Dev Bridge

个人开发工具：在飞书里接收 Claude Code 的进度，点选待决选项，让会话继续执行。

**状态**：**0.4.4 已发布**：问题卡「上下文」块（`ask_user context`）、后台 serve 无窗口。main 另有未发布的**选项说明**（`ask_user option_descriptions`：每个选项附带一句代价/影响，与按钮编号对应）。包含 `/say` 注入当前本地会话、结束回复全文发送、`/run` 独立新会话与 `--force` 确认、`doctor` 自检与 serve 遥测、hooks/MCP 接入、`remote on/off`、`install.ps1` + `init`、手机 `/run`、自适应进度、`/stop`、多问题卡、Card 2.0、帮助卡与群内初始化。250 tests。下一步按需多 IM / 多 agent。总计划见 `docs/PLAND.md`。

## 目标

- Claude 停下等输入时（权限、选项、计划审阅），手机收到飞书卡片
- 在卡片上点选后，Claude 自动续跑
- 只发摘要、文件名、选项；不发代码正文、diff、密钥
- bridge 故障时退化为普通交互式开发，不阻塞本机使用

## 方案与阶段

选定方案：飞书自建应用 + 交互卡片 + 本地桥接（设计文档 Approach C），分三段落地，每段可独立使用、可随时停。

- **C0 · 可行性 spike（0.5 天）**：✅ **已完成（2026-12-13，PASS）**。验证了 ① 能发 interactive card；② 长连接能收到按钮回调；③ 回调含操作人 `open_id`。传输方式确定为**长连接（WebSocket）**：免公网 IP、不暴露本地端口；HTTP 回调 + 内网穿透仅作退路。计划见 `docs/plans/2026-12-12-c0-plan.md`，记录见 `docs/record/2026-12-13-c0.md`。
- **C1 · 通知 + 续跑（1–1.5 天）**：hooks 推送状态卡；Claude 待决时写 `pending-question.json` 并结束回合；卡片按钮即选项，点击后 bridge 执行 `claude --resume <session-id> -p "<answer>" --bg`。**每个项目对应一个飞书群**，bridge 维护「项目根路径 → `chat_id`」映射（见 `docs/decisions/2026-12-13-project-per-group.md`）。⚠️ **2026-12-13 kill-gate 失败**：`--resume` 不能接管运行中的会话，C1 原机制不成立，见 `docs/record/2026-12-13-c1-killgate.md`。
- **C2 · 流式/权限桥（2–3 天，已选定并验证）**：bridge 用 `claude-agent-sdk` 宿主 Claude 会话；`can_use_tool` 把权限请求转成卡片；自定义 `mcp__bridge__ask_user` 把问题转成卡片；stream-json 输出事件。2026-12-13 kill-gate 通过，见 `docs/record/2026-12-13-c2-killgate.md` 与 ADR `docs/decisions/2026-12-13-c2-stream-json.md`。

## 约束

- 个人工具，不依赖 GR_Worktable 仓库的任何代码
- 发往飞书的内容只含：阶段、文件名/摘要、选项、会话标识；不含代码正文、diff、密钥、环境变量
- bridge 只监听 loopback；飞书操作人必须通过 `open_id` 白名单校验
- **同一个飞书应用同时只能有一个长连接客户端**；启动 bridge 前必须停止 C0 spike 等旧监听进程，否则回调会被分发到旧连接
- bridge 不可用时，Claude Code 必须能按普通交互模式继续工作

## 结构

```
bridge/      本地 daemon：飞书长连接 + SDK 会话宿主 + 控制面 + 本地会话 hooks/MCP
install.ps1  一键安装脚本（venv + init 向导）
scripts/     开发脚本（C0 spike、Card 2.0 探测）
hooks/       C1 遗留目录（已清空）；本地会话 hooks 由 `feishu-bridge hooks install` 写入项目
tests/
docs/        设计文档、计划与执行记录
```

## 一键安装（新用户）

前提：Windows、Python 3.14+、Claude Code 已安装登录、有创建飞书自建应用权限。

```powershell
irm https://raw.githubusercontent.com/RGeo1/Message-Bridge/main/install.ps1 | iex
```

脚本会：

1. 在 `%LOCALAPPDATA%\feishu-dev-bridge\venv` 创建环境并安装
2. 运行 `feishu-bridge init` 交互式向导

`init` 会依次：

- 显示飞书应用创建步骤（权限、事件、发布）
- 询问 App ID / App Secret（自动校验）并写入 `.env`
- 询问项目目录，启动 `serve` 和配置模式
- 提示你拉机器人进群、@机器人 发送项目路径
- 自动完成白名单和绑定，最后输出使用指南

已有安装可直接运行：

```powershell
feishu-bridge init
```

> 一键脚本优先安装最新 GitHub Release wheel；没有可用 Release 时回退 main 源码。

## 一条命令配置（0.4.0+）

前提：已完成「新用户快速开始 → 1. 创建飞书自建应用」，并把 App ID/Secret 写入 `.env`。

> **0.4.0+** 的 wheel 已包含 `setup`、本地会话接入和 `init`；更早的 wheel 请升级，或按下方「手动流程」。

### 第一次配置（Claude Code）

1. 在 bridge 仓库目录打开 Claude Code。
2. 输入：

   ```text
   /feishu-setup
   ```

   终端等价：`feishu-bridge setup`。
3. 它会检查 CLI 与 `.env`，进入 **15 分钟配置模式**并保持 serve 运行。
4. 在飞书：
   - 新建项目群，把机器人拉进去（建群时同时拉也可以）
   - @机器人 发送项目根目录的**绝对路径**（或提交初始化卡）
5. 自动完成：首个发送者加入白名单 → 绑定项目 → 初始化完成卡 → 配置模式结束。
   若该项目还没装 hooks，完成卡会直接出现「开启远程模式」按钮，点一下即可免去终端操作。
6. 群里发 `@机器人 /run 实现 X` 验证。

如果 `.env` 缺凭证，命令会提示文件路径和模板并停止；App Secret 只写本机，不经过聊天。

### 其他项目

**不需要重新安装，也不需要重新做首次配置。** 同一个机器人、同一个 `serve` 可以服务多个项目，按群区分。

1. 确认 bridge 在运行：`feishu-bridge serve`，或已开启 `autostart on`。
2. 新建一个项目群，把同一个机器人拉进去。
3. 机器人会自动发「初始化配置」卡（建群时同时拉也可以，30 秒内扫描补发）；也可以 @机器人 触发。
4. 填入/发送新项目的绝对路径。
5. 收到「初始化完成」后直接在这个群 `/run`。

规则：

- 一个群 ↔ 一个项目；一个项目只能绑定一个群
- 项目已绑定其他群会被拒绝；旧群解散后会自动释放绑定
- 更换目录：`/rebind <路径>`
- 查看当前映射：`feishu-bridge status`

> 飞书控制台创建应用、权限/事件订阅、发布版本仍需手动做一次。

## 新用户快速开始

### 0. 准备

- Windows 10/11（当前主要在 Windows 验证）
- Python **3.14+**
- **Claude Code CLI 已安装并登录**（终端能运行 `claude`；bridge 通过 `claude-agent-sdk` 调用本机 Claude Code）
- 飞书账号，且有创建企业自建应用的权限

### 1. 创建飞书自建应用

1. 打开 <https://open.feishu.cn/app> → 创建企业自建应用。
2. 「添加应用能力」→ 机器人。
3. 「权限管理」按控制台实际名称开通：
   - 发送消息（`im:message` / `im:message:send_as_bot`）
   - 获取群组中 @机器人 消息（`im:message.group_at_msg:readonly`）
   - 获取群列表（`im:chat:readonly`，初始化扫描需要）
   - 控制台提示的群信息/群成员读取权限
4. 「事件与回调」→ 使用**长连接**：
   - 回调配置：`card.action.trigger`（卡片回传交互）
   - 事件配置：`im.message.receive_v1`（接收消息）
   - 建议：`im.chat.member.bot.added_v1`（机器人进群）
5. 「版本管理与发布」→ 创建版本并发布（企业可能需要管理员审核）。
6. 「凭证与基础信息」→ 记下 **App ID / App Secret**。

### 2. 安装

- **0.4.0+ wheel**：见「安装 → 方式一」；可用上方的 `/feishu-setup` 一条命令完成白名单与群绑定。
- **0.3.0 及更早的 wheel**：不包含 `setup`，请按本页步骤 4–6 手动配置，或升级。
- **仓库版**：见「安装 → 方式二」；同样支持 `/feishu-setup`。

### 3. 配置凭证

创建状态目录和 `.env`（PowerShell）：

```powershell
mkdir "$env:LOCALAPPDATA\feishu-dev-bridge" -Force
notepad "$env:LOCALAPPDATA\feishu-dev-bridge\.env"
```

内容：

```ini
FEISHU_APP_ID=cli_xxxxxxxx
FEISHU_APP_SECRET=xxxxxxxx
ALLOWED_OPEN_IDS=
```

也可以使用真实环境变量。`ALLOWED_OPEN_IDS` 可以先留空。

### 4. 启动（手动流程）

```powershell
feishu-bridge serve
```

白名单为空时所有命令都会被拒绝，这是正常的；下一步先获取你的 `open_id`。0.4.0+ 可直接用 `/feishu-setup` 跳过这一手动流程。

### 5. 获取 open_id 并加入白名单

1. 把机器人拉进一个飞书群。
2. 在群里 @机器人 发任意消息（如“你好”）。
3. 机器人会回复：`无权限。你的 open_id 是 ou_xxxxxxxx...`。
4. 把它写入 `.env`：

```ini
ALLOWED_OPEN_IDS=ou_xxxxxxxx
```

5. 重启 serve（`feishu-bridge stop` 后重新 `feishu-bridge serve`）。

### 6. 初始化项目群

- 机器人被拉进未配置的群后会自动发「初始化配置」卡（或在群里 @机器人）。
- 填入**项目根目录的绝对路径**并提交。
- 收到「初始化完成」即可使用；无需重启。

### 7. 使用

```text
@机器人 /run 实现登录页
@机器人 /sessions
@机器人 /stop <短 id>
@机器人 /progress
@机器人 /help
```

推荐先发 `/help`；不知道命令时随便 @机器人 说话也会回帮助。

### 8. 可选：开机自启

```powershell
feishu-bridge autostart on --project "$env:USERPROFILE"
feishu-bridge autostart status
feishu-bridge autostart off
```

### 常见问题

- **收不到卡片**：确认事件/权限已发布版本；重启 `feishu-bridge serve`；同一个飞书应用只能有一个长连接客户端。
- **建群时同时拉机器人没反应**：bridge 每 30 秒扫描未配置群并补发初始化卡；也可以 @机器人 触发。
- **无权限**：回复/提示里会带你的 `open_id`，加入白名单后重启。
- **离开前确认**：`feishu-bridge doctor`，全绿才真正就绪。
- **serve 自己退出了**：下次启动会在 `serve.log` 记录「上次没有正常退出」；`doctor` 也会提示。`autostart` 只在登录时启动 serve，运行中崩溃仍不会自愈。
- **本地排查**：`feishu-bridge status`、`feishu-bridge events --limit 30`、`feishu-bridge watch`。

## 安装

**方式一：全局工具（推荐，任意目录可用）**

用 uv 把它装成全局命令，不需要克隆仓库，也不用记安装路径：

```powershell
uv tool install https://github.com/RGeo1/Message-Bridge/releases/download/v0.4.4/feishu_develop_bridge-0.4.4-py3-none-any.whl
feishu-bridge --help
```

之后在**任意项目目录**：

```powershell
cd E:\项目\某项目
feishu-bridge remote on      # 装 hooks + 切 remote（首次先 feishu-bridge init 配置凭证）
```

**方式二：项目内 wheel**

```powershell
python -m venv .venv
.venv\Scripts\pip install feishu_develop_bridge-0.4.4-py3-none-any.whl
.venv\Scripts\feishu-bridge --help
```

**方式三：仓库 editable（开发）**

```bash
cd feishu-develop-bridge
uv venv
uv pip install -e ".[dev]"
```

或：

```bash
python -m venv .venv
.venv\Scripts\pip install -e ".[dev]"
```

安装后 `feishu-bridge` 在任意目录可用（全局工具），或激活项目 venv 后直接调用。需要 Python 3.14+。

## 使用

```bash
# 一条命令配置：自动白名单 + 群绑定，完成后继续 serve
feishu-bridge setup
feishu-bridge setup-status

# 本地 Claude Code 会话接入（远程 HITL）
feishu-bridge remote on     # 离开电脑前（自动安装 hooks、启动 serve、切远程）
feishu-bridge remote off    # 回到电脑后
feishu-bridge remote status

# 就绪自检：离开电脑前跑一次
feishu-bridge doctor
feishu-bridge doctor --json   # 机器可读，失败时退出码为 1

# 常驻：一个飞书长连接，托管多个 Claude 会话
feishu-bridge serve

# 另开终端：提交会话 / 查看 / 停止
feishu-bridge start --project . --prompt "实现 X"
feishu-bridge sessions
feishu-bridge stop-session <短 id>   # 停止一个会话
feishu-bridge stop                    # 停止 serve 进程

# 本地进度（headless 时看会话与事件）
feishu-bridge events --limit 30
feishu-bridge watch

# 单轮（不开 serve）
feishu-bridge run --project . --prompt "实现 X"

# 可选：开机自启（默认关闭）
feishu-bridge autostart on --project .
feishu-bridge autostart status
feishu-bridge autostart off
```

仓库开发时可用 `python -m bridge.main <命令>` 替代 `feishu-bridge <命令>`。

状态目录是 `%LOCALAPPDATA%\feishu-dev-bridge`：

- `.env`：飞书凭证与白名单（也可用真实环境变量）
- `config.toml`：项目映射、白名单、进度/超时等可选配置
- `bindings.json`：群内初始化写入的动态绑定
- `pending.json` / `events.jsonl`：待决与事件记录

`config.toml` 里明确写了 `allowed_open_ids` 时，会覆盖 `.env`/环境变量里的白名单（防止旧项目 `.env` 放宽权限）。

### 手机 @机器人

`serve` 常驻时，在项目群 @机器人 发送文本命令：

| 命令 | 作用 |
|---|---|
| `/run <任务>` | 在当前群对应的项目里开新会话，回“已提交”及短 id |
| `/say <文字>` | 把消息注入**当前正在运行的本地 Claude Code 会话**，让它继续执行（实验性，依赖 Claude Code 内部会话通道） |
| `/sessions` | 列出本群会话（短 id、状态、已运行时长） |
| `/progress` | 查看/调整进度推送：`auto`、`off`、`milestones`、`interval`；`style compact|detailed`；`reset` |
| `/stop <短 id>` | 停止会话；不带 id 时显示用法与运行中会话 |
| `/help` | 显示命令说明 |

要求：

- 飞书应用已订阅事件 `im.message.receive_v1`，并开通群聊 @机器人 消息读取权限。
- 发送人在白名单（`config.toml` 的 `allowed_open_ids` 或 `.env` 的 `ALLOWED_OPEN_IDS`）内。
- 群尚未绑定项目时，机器人会引导初始化；已绑定群直接使用。
- 同一个飞书应用同时只能有一个长连接客户端，只运行一个 `serve`。

### 不知道命令怎么办

- 任何 @机器人 的**非命令文本**或未知命令都会自动回帮助卡。
- `/help` 查看全部命令；`/help run`、`/help progress` 等查看单条命令的用法与示例。
- 别名：`/?`、`/？`、`/菜单`、`/指令`、`/命令`、`/帮助`、`/h`；不带斜杠的“帮助/help/菜单”也可以。
- 机器人被拉进群时（需在控制台订阅 `im.chat.member.bot.added_v1`）会自动发欢迎语 + 帮助卡；未配置项目时发配置指引。

### 本地 Claude Code 会话接入（本地 / 远程模式）

适合：你正在本地 Claude Code（PyCharm/终端）开发，临时离开（健身、会议）后仍想用飞书处理 HITL。

**最简单用法：两条命令**

```powershell
# 在项目目录执行；不在项目目录时加 --project "E:\项目\..."
feishu-bridge remote on    # 离开电脑前
# 重启/继续本地 Claude Code 会话：claude --continue
# ...去健身...
feishu-bridge remote off   # 回来后
# 再重启/继续一次，恢复原生弹窗
```

每一步为什么需要：

| 步骤 | 原因 |
|---|---|
| `remote on` | 自动为当前项目安装 hooks/MCP（如果还没装）、确保 `serve` 在跑、切到远程模式，并把原生 AskUserQuestion 加入禁用列表 |
| 重启/`claude --continue` | hooks 和 `permissions.deny` 只在 Claude Code 启动时读取；不重启的话原生问题弹窗仍会出现 |
| `remote off` | 立即切回本地模式：hooks 停止发飞书、移除 AskUserQuestion 禁用 |
| 再重启一次 | 让原生 AskUserQuestion 恢复；不重启也能继续用本地权限/进度，只是问题仍走 MCP |

`remote on` 会自动启动 `serve`（写日志到状态目录 `serve.log`）；`remote status` 可看模式、项目、serve 状态。`remote toggle` 在 on/off 间切换。`remote on` 会在 autostart 未开启时提示——serve 退出后不会自愈。

**离开前自检 `feishu-bridge doctor`**

一次检查并给出结论（`ok` / `warn` / `fail`）：

| 检查 | 说明 |
|---|---|
| 凭证 / 白名单 | App ID/Secret 是否存在；白名单是否为空 |
| 群绑定 | 当前项目是否映射到飞书群 |
| serve | 控制端口是否健康（未运行 = fail） |
| 上次退出 | 上次 serve 是否异常退出（被强杀或崩溃；正常关闭不报） |
| 模式 / hooks / MCP / 原生弹窗 | 远程模式所需的本项目配置是否齐全 |
| autostart | 开机登录时是否自动启动 serve；未开启时警告 |
| 发送失败 | 近 24 小时是否有卡片发送失败 |

结论为「可以离开电脑」才算完全就绪；有 `fail` 时命令退出码为 1。

**高级命令**

```powershell
feishu-bridge hooks install --project "E:\项目\Python项目\我的项目"
feishu-bridge hooks uninstall --project <目录>
feishu-bridge mode local|remote|status
```

| 模式 | 行为 |
|---|---|
| `local`（默认） | hooks 直接放行；原生权限/问题/计划弹窗；**不发飞书提醒** |
| `remote` | 权限走飞书卡；问题走 `mcp__bridge__ask_user`（原生 AskUserQuestion 被禁用）；进度走飞书 |

- `auto` / `bypassPermissions` / `dontAsk` 仍然尊重本地自动处理，不发权限卡；要远程权限确认请用 default/manual 模式。
- **原生 plan 弹窗无法远程**：远程模式请用 MCP 问题卡“批准/修改”，或改用 `/run` 托管会话。
- 远程模式暂不支持停止本地会话。

**`/run` 与本地远程模式的区别**

| | `/run`（bridge 托管） | 本地 Claude Code + remote |
|---|---|---|
| 会话归属 | bridge 进程 | 本地 Claude Code 进程 |
| 本地 TUI | 无 | 有 |
| 当前上下文 | 新会话 | 保持当前会话（重启后 `--continue`） |
| 适合 | 人不在电脑前，从手机开新任务 | 正在本地开发，临时离开继续同一任务 |
| 计划审批 | 飞书计划卡 | MCP“批准/修改”问题卡 |
| 远程停止 | `/stop` | 暂不支持 |

### 进度推送（自适应）

默认 `auto`：只有本机键鼠空闲 ≥ `progress_active_idle_s` 且距上次进度足够久时才发；间隔会随“无手机交互的发送次数”退避（上限 `progress_max_gap_s`），你点卡或发消息后重置。在本机写代码时手机不会被进度卡打扰。`milestones` 为事件驱动（首个里程碑立即发，之后 10s 防抖），`interval` 为固定间隔，`off` 只保留完成/出错状态卡。启动卡和进度卡带「停止」按钮，可直接中止会话。

`config.toml` 可选：

```toml
progress_mode = "auto"        # auto | off | milestones | interval
progress_style = "compact"    # compact | detailed
progress_interval_s = 60
progress_active_idle_s = 120
progress_min_gap_s = 60
progress_max_gap_s = 600
```

`/progress` 设置的偏好保存在状态目录的 `progress-prefs.json`，重启后仍生效；`/progress reset` 回到 config。

### 卡片类型

- **权限卡**：允许 / 拒绝
- **单选问题卡**：模型给出的选项，点一个即回填
- **多选问题卡**：选项 toggle + 提交，可多选
- **单选+文本**：选项单选 + 输入补充 + 点「提交」时一起回填（点选项不会立即提交）
- **多选+文本**：toggle 多个选项，可再补充文本，一起提交
- **自由文本卡**：输入框 + 提交
- **多问题卡**：一张卡回答多个问题（单选/多选混用）；带“自行补充”的题使用下拉 + 输入，补充与选项互斥（文本优先）；一次提交
- **计划卡**：批准 / 拒绝

### 新增项目（群内初始化）

1. **建群并拉机器人**：为项目建一个飞书群，把机器人拉进去（建群时同时勾选机器人也可以）。
2. **填写初始化卡**：机器人会自动发「初始化配置」卡，填入项目根目录的绝对路径并提交。
   - 没收到自动卡：在群里 @机器人 发任意消息，会回初始化卡
   - 也可以直接 @机器人 发送目录路径，或 `/bind <路径>`
3. **完成**：收到「初始化完成」后即可在群里 `@机器人 /run <任务>`，**不需要重启 bridge**。

说明：

- 动态绑定保存在 `%LOCALAPPDATA%\feishu-dev-bridge\bindings.json`，与 `config.toml` 合并，重启后仍生效。
- 一个群一个项目；项目已绑定到别的群会被拒绝。
- 旧群解散/机器人已不在时，绑定冲突检查会自动清理旧绑定，允许项目绑定到新群。
- 已绑定群更换目录：`/rebind <路径>`。
- 机器人每 30 秒扫描一次未配置群并自动发初始化卡（兜底飞书不投递 bot_added 的情况）；可用 `onboarding_scan` / `onboarding_scan_interval_s` 调整。

<details>
<summary>高级：手动配置 config.toml</summary>

```toml
[projects.'E:\项目\Python项目\新项目']
chat_id = "oc_xxxxxxxx"
```

`chat_id` 可在 bridge 仓库目录执行 `.venv\Scripts\python.exe scripts\c0_spike.py chats` 获取。修改后重启 serve 生效。一般不需要手动配置，群内初始化会写入 `bindings.json`。
</details>

新项目**不需要** `.env`、hooks 或 bridge 代码；白名单是全局的。同一个飞书应用只能有一个 `serve`，不要为新项目再起一个。

## 文档

- **总执行计划与阶段记录：`docs/PLAND.md`**（每次阶段推进/发版/PR 合并后更新）
- 设计：`docs/designs/feishu-dev-bridge.md`（2026-12-12 由 /office-hours 生成；方案已落地）
- C0 执行计划：`docs/plans/2026-12-12-c0-plan.md`
- 决策：`docs/decisions/`（每个决策一份，日期命名）
- 记录：`docs/record/`（每个阶段一份，日期命名）

## 验收与 KILL 线

- 成功标准：卡片含 2–3 个选项，点选后 Claude 在 15 秒内继续执行；从停下到手机收到卡片 ≤ 10 秒；连续 10 次往返无丢单、无重复执行。
- KILL 线：**2026-12-19** 前若「停下 → 卡片送达 → 点选 → 续跑」无法连续 10 次 < 15 秒，或卡片回调无法在无公网 IP 下到达本地进程，则降级为单向通知（Approach B）+ SSH/Remote Control 兜底。

## 开发

- 安装：见「安装 → 方式二：仓库 editable（开发）」。
- 测试：`.venv\Scripts\python.exe -m pytest -q`（当前基线 224 passed）。
- 打包：`python -m build`；CI 在 PR 上跑 pytest 与 build 两个 job。
- 文档：阶段推进、发版或 PR 合并后更新 `docs/PLAND.md`，并在 `docs/record/` 补一份记录。
- 版本单一来源：`bridge/__init__.py` 的 `__version__`。
