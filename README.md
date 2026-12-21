# Feishu Dev Bridge

在飞书里处理 Claude Code 的待决输入：权限确认、选择题、计划审批、进度通知，手机上点一下就能让会话继续。

## 它能做什么

- Claude 停下等输入时，飞书收到卡片；点选后自动回填，会话继续
- 两种会话都支持：手机 `/run` 开新会话；本地会话用 hooks/MCP 接入、`/say` 续跑
- 权限/问题/计划卡带上下文和每个选项的说明，不看终端也能判断
- bridge 不可用时自动退回普通交互开发，不阻塞本机使用

## 前置条件

- Windows 10/11，Python **3.14+**
- Claude Code CLI 已安装并登录（终端能运行 `claude`）
- 飞书账号，有创建企业自建应用的权限

## 安装（一次性）

推荐**全局工具**，装完在任意目录可用：

```powershell
uv tool install https://github.com/RGeo1/Message-Bridge/releases/download/v0.4.4/feishu_develop_bridge-0.4.4-py3-none-any.whl
```

重开终端让 PATH 生效，然后确认：

```powershell
feishu-bridge --help
```

也可以在**项目里单独装**（不推荐和业务依赖混放）：

```powershell
python -m venv .venv
.venv\Scripts\pip install <上面的 wheel 链接>
```

## 第一步：创建飞书自建应用

1. 打开 <https://open.feishu.cn/app> → 创建企业自建应用
2. 「添加应用能力」→ 机器人
3. 「权限管理」开通：发消息、读取群中 @机器人 消息、读取群列表
4. 「事件与回调」使用**长连接**：
   - 回调：`card.action.trigger`
   - 事件：`im.message.receive_v1`、建议加 `im.chat.member.bot.added_v1`
5. 「版本管理与发布」创建版本并发布
6. 「凭证与基础信息」记下 **App ID / App Secret**

## 第二步：初始化

```powershell
feishu-bridge init
```

向导会依次：校验凭证 → 写入共享 `.env` → 启动 serve → 等你把机器人拉进群并发送项目路径 → 完成白名单和绑定 → 输出使用指南。

凭证只写本机 `%LOCALAPPDATA%\feishu-dev-bridge\.env`，不经过聊天。

## 第三步：绑定项目并开启远程

1. 新建项目群，把机器人拉进去
2. 群里 @机器人 发送项目根目录的绝对路径：

   ```
   @Bridge E:\项目\Python项目\某个项目
   ```

3. 收到「初始化完成」卡；如果该项目还没装 hooks，卡上直接点 **开启远程模式**

点完后会自动安装项目 hooks、切换远程模式、确保 serve 运行。终端等价命令：

```powershell
cd <项目目录>
feishu-bridge remote on
```

## 第四步：让项目会话生效

在该项目目录重启 Claude Code 会话（hooks 和 MCP 只在会话启动时加载）：

```powershell
claude --continue
```

## 日常使用

飞书群内 @机器人：

| 命令 | 作用 |
|---|---|
| `/run <任务>` | 开新会话执行任务（`--new`/`--force` 强制新建） |
| `/say <文字>` | 注入当前本地会话继续执行；有多个会话时先发卡选择目标；目标忙碌时会提示消息已排队（实验性） |
| `/takeover <任务>` | 结束空闲的本地会话进程，由 bridge 接管**同一对话**继续执行（本地窗口会关闭） |
| `/continue <任务>` | 继续**当前会话**（同一对话上下文，不需要 id）；`/c` 为别名 |
| `/sessions` | 托管会话（序号，★ 为当前）+ 本地会话（pid/状态） |
| `/switch <序号>` | 切换当前会话，之后 `/continue` 作用于它 |
| `/stop [序号]` | 停止当前会话（或指定序号）；卡片上也有停止按钮 |
| `/progress` | 进度策略：`auto/off/milestones/interval`、`style`、`reset` |
| `/help` | 帮助；`/help run` 查看单条命令 |

本地开发时（离开电脑/回来）：

```powershell
feishu-bridge remote on     # 离开前：装 hooks、起 serve、切远程
feishu-bridge remote off    # 回来后：切回本地原生弹窗
feishu-bridge doctor        # 离开前自检，有 fail 时退出码 1
feishu-bridge autostart on  # 可选：登录后自动启动 serve
```

`doctor` 检查凭证、白名单、群绑定、serve、上次退出、模式、hooks、MCP、原生弹窗、autostart、近 24 小时发送失败。

## 卡片类型

- 权限卡：允许 / 拒绝
- 问题卡：单选、多选、自由文本、多选/单选+补充、一卡多题
- 计划卡：批准 / 拒绝（原生 plan 弹窗无法远程）
- 进度卡：自适应推送，带「停止会话」按钮
- 完成/出错卡：会话结束时发送；长回复分条全文发送

## 安全边界

- bridge 只监听 loopback；操作人必须通过 `open_id` 白名单
- remote 模式会关闭 gstack 的 `destructive_guard`，由 bridge 在飞书确认破坏性命令（`git push --force/--delete`、`reset --hard`、`rm -rf` 等）；切回 local 会自动恢复守卫
- 一个飞书应用同时只能有一个 serve 长连接
- 发往飞书的常规内容只有摘要、文件名、选项；会话结束回复是唯一全文例外（密钥仍脱敏）
- 每个项目绑定一个群；一个群只对应一个项目

## 常见问题

- **收不到卡片**：确认应用版本已发布、事件订阅正确、serve 在运行、没有第二个 serve
- **无权限**：机器人回复会带你的 `open_id`，加入白名单后重启 serve
- **群里拉机器人没反应**：bridge 每 30 秒扫描未配置群补发初始化卡，也可以 @机器人 触发
- **项目已绑定别的群**：用 `/rebind <路径>` 换绑；旧群解散会自动释放
- **serve 异常退出**：下次启动与 `doctor` 都会报告；`serve.log` 有详情

## 文档与开发

- 总计划与阶段记录：`docs/PLAND.md`
- 设计：`docs/designs/feishu-dev-bridge.md`；决策：`docs/decisions/`；记录：`docs/record/`
- 仓库开发安装：`uv venv && uv pip install -e ".[dev]"`
- 测试：`.venv\Scripts\python.exe -m pytest -q`
- 版本单一来源：`bridge/__init__.py` 的 `__version__`
