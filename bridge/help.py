"""Help cards and the bot-added welcome.

The card is the phone-side entry point for discovering commands; README is the
desktop reference.
"""

from __future__ import annotations

from typing import Any

from .card2 import card2, grey, hr, md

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
    "sessions": {
        "title": "/sessions 查看会话",
        "usage": "/sessions",
        "summary": "列出本群最近的会话：短 id、状态、已运行时间。",
        "examples": ["@机器人 /sessions"],
        "notes": ["短 id 用于 /stop；也可以直接点卡片上的停止按钮。"],
    },
    "stop": {
        "title": "/stop 停止会话",
        "usage": "/stop <短 id>",
        "summary": "停止一个正在运行的会话；待决卡片会变成「已停止」。",
        "examples": ["@机器人 /stop a1b2c3d4"],
        "notes": [
            "不带 id 时显示运行中的会话列表。",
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
    "help": {
        "title": "/help 帮助",
        "usage": "/help [命令]",
        "summary": "显示全部命令，或某条命令的详细说明。",
        "examples": ["@机器人 /help", "@机器人 /help run"],
        "notes": ["直接 @我 发一句需求也可以；忘了命令就随便 @我 一下。"],
    },
}

_ORDER = ["run", "sessions", "stop", "progress", "help"]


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


def unconfigured_card() -> dict[str, Any]:
    elements = [
        md("我已加入本群，但本群还没有映射到项目，暂时不能发起会话。"),
        md(
            "**管理员配置**\n"
            "1. 在 `config.toml` 的 `[projects]` 中添加本群 `chat_id`。\n"
            "2. 确保发送人在 `allowed_open_ids` 白名单中。\n"
            "3. 重启 `feishu-bridge serve`。"
        ),
        grey("配置完成后，@我 发 /help 即可查看命令。"),
    ]
    return card2("需要配置", "Feishu Dev Bridge", "orange", elements)


def welcome_text(project_name: str) -> str:
    return f"我已加入本群，可以为「{project_name}」在手机上推进 Claude Code。"
