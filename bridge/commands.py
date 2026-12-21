"""Parse group @bot message text into bridge commands."""

from __future__ import annotations

import re
from dataclasses import dataclass

MAX_TASK_CHARS = 4000
_MENTION_RE = re.compile(r"@_user_\d+")
HELP_ALIASES = {"help", "h", "?", "？", "菜单", "指令", "命令", "帮助"}

HELP_TEXT = (
    "可用命令：\n"
    "/run <任务> — 开新会话执行任务（独立会话，不接入本地窗口；本地会话"
    "运行时需 /run --force 确认）\n"
    "/say <文字> — 把消息注入当前本地会话，让它继续执行（实验性）\n"
    "/takeover <任务> — 接管当前本地会话的同一对话，由 bridge 继续执行\n"
    "/continue <任务> — 继续当前会话（不需要 id；/c 为别名）\n"
    "/switch <序号> — 切换当前会话（序号来自 /sessions）\n"
    "/sessions — 查看本群会话\n"
    "/progress — 查看/调整进度推送（auto/off/milestones/interval）\n"
    "/stop <短 id> — 停止一个会话\n"
    "/help — 显示本帮助"
)


@dataclass(frozen=True)
class Command:
    name: str  # run | say | sessions | stop | help | unknown
    arg: str = ""


def strip_mentions(text: str) -> str:
    """Remove Feishu's `@_user_N` placeholders left by mentions."""
    return _MENTION_RE.sub(" ", text or "").strip()


def parse_command(text: str) -> Command:
    clean = strip_mentions(text)
    if not clean:
        return Command("unknown", "")
    parts = clean.split(maxsplit=1)
    head = parts[0]
    arg = parts[1].strip() if len(parts) > 1 else ""
    if clean.startswith("/"):
        name = head[1:].strip().lower()
    else:
        name = head.strip().lower()
        if name not in HELP_ALIASES:
            return Command("unknown", clean)
    if name in HELP_ALIASES:
        return Command("help", arg)
    if name == "c":
        name = "continue"
    if name in {
        "run",
        "say",
        "takeover",
        "continue",
        "switch",
        "sessions",
        "progress",
        "stop",
        "bind",
        "rebind",
    }:
        return Command(name, arg)
    return Command("unknown", clean)
