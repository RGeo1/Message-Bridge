"""Local/remote mode for the local-session adapter.

- local (default): hooks pass through, native Claude Code dialogs, no Feishu HITL.
- remote: hooks route permissions/questions/progress to Feishu; native
  AskUserQuestion is denied (strict) and must use mcp__bridge__ask_user.

The mode file is read by the hook CLI on every event, so permission/progress
changes take effect immediately. The AskUserQuestion deny is a project setting
snapshotted at session start, so switching modes requires restarting/continuing
the local Claude Code session.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

MODE_FILE_NAME = "mode.json"
MODES = {"local", "remote"}


def mode_path(state_dir: Path) -> Path:
    return Path(state_dir) / MODE_FILE_NAME


def load_mode(state_dir: Path) -> str:
    path = mode_path(state_dir)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "local"
    mode = str(data.get("mode") or "").strip().lower()
    return mode if mode in MODES else "local"


def save_mode(state_dir: Path, mode: str) -> str:
    value = str(mode or "").strip().lower()
    if value not in MODES:
        raise ValueError(f"unsupported mode: {mode}")
    path = mode_path(state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps({"mode": value}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(tmp, path)
    return value
