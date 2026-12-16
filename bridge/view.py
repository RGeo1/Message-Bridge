"""Local, read-only progress views.

The bridge writes a JSONL event stream to the state directory. These helpers
render the recent tail in a terminal; they never mutate state.
"""

from __future__ import annotations

import json
import time
from collections import deque
from pathlib import Path
from typing import Any


def read_recent_events(
    state_dir: Path, limit: int = 20, session_id: str | None = None
) -> list[dict[str, Any]]:
    path = Path(state_dir) / "events.jsonl"
    if not path.is_file():
        return []
    buff: deque[str] = deque(maxlen=max(limit * 5, 200))
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                buff.append(line)
    except OSError:
        return []

    events: list[dict[str, Any]] = []
    for line in buff:
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if session_id and event.get("session_id") != session_id:
            continue
        events.append(event)
    return events[-limit:]


def format_event(event: dict[str, Any]) -> str:
    try:
        ts = float(event.get("ts", 0))
    except (TypeError, ValueError):
        ts = 0
    try:
        clock = time.strftime("%H:%M:%S", time.localtime(ts))
    except (OSError, OverflowError, ValueError):
        clock = "--:--:--"
    kind = str(event.get("type", "?"))
    project = Path(str(event.get("project") or "")).name
    session = str(event.get("session_id") or "")[:8]

    detail = ""
    if kind == "result":
        detail = str(event.get("summary") or "")[:100]
        if event.get("is_error"):
            detail = "ERROR " + detail
    elif kind == "tool_use":
        detail = str(event.get("tool") or "")
    elif kind == "card_sent":
        detail = f"{event.get('kind')} {str(event.get('message_id') or '')[:14]}"
    elif kind == "init":
        detail = f"model={event.get('model')} session={session}"
    elif kind == "send_failed":
        detail = str(event.get("error") or "")

    parts = [clock, f"{kind:10}", project, session, detail]
    return "  ".join(part for part in parts if part).rstrip()


def format_sessions(sessions: list[dict[str, Any]]) -> str:
    if not sessions:
        return "（没有会话）"
    lines = ["ID        STATE    PROJECT / LABEL                      SESSION"]
    for item in sessions:
        lines.append(
            f"{str(item.get('id') or '')[:8]:8}  "
            f"{str(item.get('state') or '?'):7}  "
            f"{str(item.get('display_name') or item.get('project') or ''):34}  "
            f"{str(item.get('session_id') or '-')[:8]}"
        )
    return "\n".join(lines)
