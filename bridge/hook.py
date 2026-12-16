"""Claude Code hook command.

Reads one hook payload from stdin, asks the local bridge for a decision, and
prints the hook JSON to stdout. If the bridge is unavailable the hook exits 0
(no decision), so Claude Code falls back to its normal local flow.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .config import default_state_dir, load_config
from .control import request as control_request
from .mode import load_mode

EVENTS = {
    "pretooluse": "PreToolUse",
    "posttooluse": "PostToolUse",
    "posttoolusefailure": "PostToolUseFailure",
    "sessionstart": "SessionStart",
    "userpromptsubmit": "UserPromptSubmit",
    "stop": "Stop",
}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw or "{}")
    except ValueError:
        return 0
    if not isinstance(payload, dict):
        return 0
    if load_mode(default_state_dir()) == "local":
        return 0

    event = str(payload.get("hook_event_name") or "")
    if not event and args:
        event = EVENTS.get(args[0].lower(), "")

    try:
        timeout = load_config(Path.cwd()).hook_timeout_s + 60
    except SystemExit:
        return 0

    try:
        status, result = control_request(
            default_state_dir(),
            "POST",
            "/hook",
            {"event": event, "payload": payload},
            timeout=timeout,
        )
    except SystemExit:
        return 0
    except Exception as exc:
        print(f"[bridge hook] request failed: {exc}", file=sys.stderr)
        return 0

    if status != 200 or not isinstance(result, dict):
        return 0

    if event == "PreToolUse":
        action = str(result.get("action") or "fallback")
        if action in {"allow", "deny"}:
            output = {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": action,
                    "permissionDecisionReason": str(result.get("reason") or ""),
                }
            }
            print(json.dumps(output, ensure_ascii=False))
    elif event == "UserPromptSubmit":
        context = str(result.get("additionalContext") or "")
        if context:
            output = {
                "hookSpecificOutput": {
                    "hookEventName": "UserPromptSubmit",
                    "additionalContext": context,
                }
            }
            print(json.dumps(output, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
