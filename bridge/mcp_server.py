"""Stdio MCP server for local Claude Code sessions.

Exposes `ask_user`, which posts to the running bridge and blocks until the
Feishu card is answered. Claude Code names it `mcp__bridge__ask_user`.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from .config import default_state_dir, load_config
from .control import request as control_request
from .mode import load_mode

server = MCPServer(
    "feishu-bridge",
    instructions=(
        "Use ask_user for questions that need the human. It sends a Feishu card "
        "and returns the selected answer. Always pass the decision context "
        "(plan summary, key numbers, impact) in `context`, and one line per "
        "option in `option_descriptions`, so the card stands alone on the phone."
    ),
)


def _call_bridge(payload: dict[str, Any]) -> str:
    if load_mode(default_state_dir()) == "local":
        return "（本地模式：请在 Claude Code 中直接回答）"
    try:
        timeout = load_config(Path.cwd()).hook_timeout_s + 60
    except SystemExit:
        timeout = 1860
    try:
        status, result = control_request(
            default_state_dir(),
            "POST",
            "/hook",
            {"event": "MCPAsk", "payload": payload},
            timeout=timeout,
        )
    except SystemExit:
        return "（bridge 未运行，请在本地回答）"
    except Exception as exc:
        return f"（bridge 调用失败：{exc}）"
    if status != 200 or not isinstance(result, dict):
        return "（bridge 未返回回答，请在本地处理）"
    return str(result.get("text") or "（没有回答）")


@server.tool()
async def ask_user(
    question: str = "",
    options: list[str] | None = None,
    multi_select: bool = False,
    allow_free_text: bool = False,
    questions: list[dict[str, Any]] | None = None,
    context: str = "",
    option_descriptions: list[str] | None = None,
) -> str:
    """Ask the human a question through Feishu and return their answer.

    Pass `context` (plan summary, key numbers, impact) so the card is
    understandable without the local terminal, and `option_descriptions`
    (aligned with `options`) so each choice carries its trade-off.
    """
    return _call_bridge(
        {
            "cwd": str(Path.cwd()),
            "session_id": os.environ.get("CLAUDE_SESSION_ID") or f"mcp-{os.getpid()}",
            "question": question,
            "options": list(options or []),
            "multi_select": bool(multi_select),
            "allow_free_text": bool(allow_free_text),
            "questions": list(questions or []),
            "context": context,
            "option_descriptions": list(option_descriptions or []),
        }
    )


def main() -> int:
    server.run("stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
