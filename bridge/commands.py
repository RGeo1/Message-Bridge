"""Parse group @bot message text into bridge commands."""

from __future__ import annotations

import re
from dataclasses import dataclass

MAX_TASK_CHARS = 4000
_MENTION_RE = re.compile(r"@_user_\d+")

HELP_TEXT = (
    "可用命令：\n"
    "/run <任务> — 在当前群对应的项目里开新会话\n"
    "/sessions — 查看本群会话\n"
    "/progress — 查看/调整进度推送（auto/off/milestones/interval）\n"
    "/stop <短 id> — 停止会话（Phase C 提供）\n"
    "/help — 显示本帮助"
)


@dataclass(frozen=True)
class Command:
    name: str  # run | sessions | stop | help | unknown
    arg: str = ""


def strip_mentions(text: str) -> str:
    """Remove Feishu's `@_user_N` placeholders left by mentions."""
    return _MENTION_RE.sub(" ", text or "").strip()


def parse_command(text: str) -> Command:
    clean = strip_mentions(text)
    if not clean.startswith("/"):
        return Command("unknown", clean)
    parts = clean.split(maxsplit=1)
    name = parts[0][1:].strip().lower()
    arg = parts[1].strip() if len(parts) > 1 else ""
    if name in {"run", "sessions", "progress", "stop", "help"}:
        return Command(name, arg)
    return Command("unknown", clean)
