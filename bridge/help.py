"""Help cards and the bot-added welcome.

The card is the phone-side entry point for discovering commands; README is the
desktop reference.
"""

from __future__ import annotations

from typing import Any

from .card2 import (
    button,
    card2,
    form,
    grey,
    hr,
    input_field,
    md,
    meta,
    submit_button,
)

HELP_TOPICS: dict[str, dict[str, Any]] = {
    "run": {
        "title": "/run 发起任务",
        "usage": "/run <任务>",
        "summary": "在当前群对应的项目里新开一个 Claude 会话。",
        "examples": [
            "@机器人 /run 实现登录页",
            "@机器人 /run 读 README 并总结项目结构",
        ],
        "notes": [
            "任务最多 4000 字符；会话在项目根目录运行。",
            "完成后会收到「完成/出错」卡。",
        ],
    },
    "say": {
        "title": "/say 注入当前本地会话",
        "usage": "/say <文字>",
        "summary": "把这句话发给正在运行的本地 Claude Code 会话，让它继续执行。",
        "examples": [
            "@机器人 /say 继续，把 0.4.3 发布完",
            "@机器人 /say 先停下来，告诉我现在的状态",
        ],
        "notes": [
            "只对同一台机器上、项目目录匹配的交互式会话生效；没有活跃会话会报错。",
            "实验性：依赖 Claude Code 内部会话通道，升级后可能失效。",
            "首次投递可能需要在本地窗口点一次「允许」。",
        ],
    },
    "takeover": {
        "title": "/takeover 接管会话",
        "usage": "/takeover <任务>",
        "summary": "结束当前本地会话进程，由 bridge 接管同一对话继续执行。",
        "examples": [
            "@机器人 /takeover 继续把移动端修复收尾并提交",
            "@机器人 /takeover --pid 4872 继续刚才的任务",
        ],
        "notes": [
            "仅空闲会话可接管；执行中的不能接管。",
            "本地窗口会关闭，对话上下文保留；结束后可 claude --continue 回到本地。",
            "接管后权限/计划走飞书卡，可以远程批准执行。",
            "多个会话时用 --pid 指定。",
        ],
    },
    "continue": {
        "title": "/continue 继续当前会话",
        "usage": "/continue <任务>",
        "summary": "继续本群的当前会话（不需要 id），用于 /run 或 /takeover 之后的多轮对话。",
        "examples": [
            "@机器人 /continue 继续把测试补齐并提交",
            "@机器人 /c 继续",
        ],
        "notes": [
            "别名 /c；当前会话由 /sessions 显示（★）。",
            "想回到旧对话先用 /switch <序号> 切换。",
            "当前会话仍在执行时不能继续，先 /stop 或等它结束。",
        ],
    },
    "switch": {
        "title": "/switch 切换当前会话",
        "usage": "/switch <序号>",
        "summary": "把某个历史会话设为当前，之后 /continue 作用于它。",
        "examples": ["@机器人 /sessions", "@机器人 /switch 2"],
        "notes": ["序号来自 /sessions；也可用短 id 前缀。"],
    },
    "sessions": {
        "title": "/sessions 查看会话",
        "usage": "/sessions",
        "summary": "列出托管会话（带序号，★ 为当前）和本地会话（pid/状态）。",
        "examples": ["@机器人 /sessions"],
        "notes": [
            "序号用于 /switch 和 /stop；短 id 仍可用于脚本或旧记录。",
            "本地会话是 /say 和 /takeover 的作用对象。",
        ],
    },
    "stop": {
        "title": "/stop 停止会话",
        "usage": "/stop [序号/短 id]",
        "summary": "停止当前运行的会话；待决卡片会变成「已停止」。",
        "examples": ["@机器人 /stop", "@机器人 /stop 2"],
        "notes": [
            "不带参数时停止当前会话；没有运行中的会话会提示列表。",
            "启动卡/进度卡上的「停止会话」按钮也可以停止。",
        ],
    },
    "progress": {
        "title": "/progress 进度推送",
        "usage": "/progress [auto|off|milestones|interval]",
        "summary": "查看或调整进度卡。默认 auto：本机空闲时才发，频率会自适应。",
        "examples": [
            "@机器人 /progress",
            "@机器人 /progress milestones",
            "@机器人 /progress style detailed",
            "@机器人 /progress reset",
        ],
        "notes": [
            "off 只保留完成/出错卡；reset 回到 config.toml 默认。",
            "偏好保存在本机状态目录，重启后仍生效。",
        ],
    },
    "bind": {
        "title": "绑定项目",
        "usage": "/bind <绝对路径>",
        "summary": "把本群绑定到一个项目目录；通常由初始化卡自动完成。",
        "examples": [
            "@机器人 /bind E:\\项目\\Python项目\\我的项目",
            "@机器人 E:\\项目\\Python项目\\我的项目",
        ],
        "notes": [
            "只有白名单内的人可以绑定；目录必须已存在。",
            "已绑定的群更换目录用 /rebind <路径>。",
        ],
    },
    "help": {
        "title": "/help 帮助",
        "usage": "/help [命令]",
        "summary": "显示全部命令，或某条命令的详细说明。",
        "examples": ["@机器人 /help", "@机器人 /help run"],
        "notes": ["直接 @我 发一句需求也可以；忘了命令就随便 @我 一下。"],
    },
}

_ORDER = [
    "run",
    "say",
    "takeover",
    "continue",
    "switch",
    "sessions",
    "stop",
    "progress",
    "bind",
    "help",
]


def _topic_elements(topic: dict[str, Any]) -> list[dict[str, Any]]:
    elements: list[dict[str, Any]] = [
        md(f"**用法**\n`{topic['usage']}`"),
        md(str(topic["summary"])),
        md("**示例**\n" + "\n".join(f"- `{item}`" for item in topic["examples"])),
    ]
    if topic.get("notes"):
        elements.append(grey("\n".join(str(note) for note in topic["notes"])))
    return elements


def help_card(
    project_name: str,
    topic: str | None = None,
    intro: str = "",
) -> dict[str, Any]:
    key = str(topic or "").strip().lower()
    if key in HELP_TOPICS:
        elements = _topic_elements(HELP_TOPICS[key])
        if intro:
            elements.insert(0, md(intro))
        return card2(
            HELP_TOPICS[key]["title"],
            project_name,
            "blue",
            elements,
        )

    elements = []
    if intro:
        elements.append(md(intro))
    elements.append(
        md("直接 @我 说需求也可以；忘了命令就 @我 发任意消息，我会回这份说明。")
    )
    for name in _ORDER:
        topic_data = HELP_TOPICS[name]
        elements.append(hr())
        elements.append(
            md(
                f"**{topic_data['usage']}**\n{topic_data['summary']}\n"
                f"示例：`{topic_data['examples'][0]}`"
            )
        )
    elements.append(grey("命令不区分大小写；短 id 来自 /sessions 或提交回执。"))
    return card2("使用说明", project_name, "blue", elements)


def setup_card(error: str = "") -> dict[str, Any]:
    elements: list[dict[str, Any]] = []
    if error:
        elements.append(md(f"**{error}**"))
    elements.extend(
        [
            md("欢迎使用 Feishu Dev Bridge。完成下面的配置后，就可以在手机上发起任务。"),
            md(
                "**① 项目开发目录（必填）**\n"
                "填写项目根目录的绝对路径，例如 `E:\\项目\\Python项目\\我的项目`。"
            ),
            form(
                "setup_form",
                [
                    input_field(
                        "project_dir",
                        "项目开发目录（绝对路径）",
                    ),
                    submit_button("完成初始化"),
                ],
            ),
            grey(
                "也可以直接 @我 发送目录路径完成绑定。"
                "其他配置默认：权限 default、进度 auto（之后可用 /progress 调整）；"
                "白名单由管理员在 config.toml 维护。"
            ),
        ]
    )
    return card2("初始化配置", "第 1 步 · 绑定项目目录", "orange", elements)


def binding_done_card(
    project_name: str,
    path: str,
    chat_id: str,
    *,
    offer_remote: bool = False,
) -> dict[str, Any]:
    elements: list[dict[str, Any]] = [
        *meta(
            [
                ("项目", project_name),
                ("群", chat_id),
                ("会话目录", path),
                ("进度", "auto（默认）"),
            ]
        ),
        hr(),
        md(
            "**现在可以**\n"
            "- `@机器人 /run 实现 X` 发起任务\n"
            "- `@机器人 /sessions` 查看会话\n"
            "- `@机器人 /help` 查看全部命令"
        ),
        grey("绑定已保存，bridge 重启后仍生效；如需更换目录用 /rebind <路径>。"),
    ]
    if offer_remote:
        elements.extend(
            [
                hr(),
                md(
                    "**开启远程模式？**\n"
                    "开启后权限、问题、计划审批和进度都会发到本群；"
                    "需要重启该项目的 Claude 会话后生效。"
                ),
                button(
                    "开启远程模式",
                    {"action": "enable_remote", "project": path, "choice": "yes"},
                    "primary",
                ),
                button(
                    "稍后",
                    {"action": "enable_remote", "project": path, "choice": "no"},
                ),
            ]
        )
    return card2("初始化完成", project_name, "green", elements)


def enable_remote_card(project_name: str, path: str) -> dict[str, Any]:
    elements = [
        md(
            f"项目 **{project_name}** 已绑定，但还没有开启远程模式。\n"
            "开启后，权限、问题、计划审批和进度都会发到本群。"
        ),
        grey(path),
        button(
            "开启远程模式",
            {"action": "enable_remote", "project": path, "choice": "yes"},
            "primary",
        ),
        button("稍后", {"action": "enable_remote", "project": path, "choice": "no"}),
        grey("也可以稍后在项目目录运行 `feishu-bridge remote on`。"),
    ]
    return card2("开启远程模式？", project_name, "blue", elements)


def no_permission_card(operator: str) -> dict[str, Any]:
    elements = [
        md("你的 open_id 不在白名单中，暂时不能初始化本群。"),
        *meta([("open_id", operator or "（未知）"), ("需要", "加入 allowed_open_ids")]),
        grey("请管理员在 config.toml 的 allowed_open_ids 中加入该 open_id 后重启 serve。"),
    ]
    return card2("无权限初始化", "Feishu Dev Bridge", "red", elements)


def welcome_text(project_name: str) -> str:
    return f"我已加入本群，可以为「{project_name}」在手机上推进 Claude Code。"
