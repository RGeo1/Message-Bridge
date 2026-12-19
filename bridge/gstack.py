"""Keep gstack's destructive-command guard in sync with the bridge mode.

In remote mode the bridge asks for destructive commands on Feishu, so gstack's
local guard is switched off; back in local mode the guard is re-enabled. Only
the single ``destructive_guard`` key is touched; other settings are preserved.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

_KEY = "destructive_guard"


def _state_dir() -> Path:
    root = os.environ.get("GSTACK_STATE_ROOT") or os.environ.get("GSTACK_HOME")
    return Path(root) if root else Path.home() / ".gstack"


def config_path() -> Path:
    return _state_dir() / "config.yaml"


def set_destructive_guard(enabled: bool) -> bool:
    """Write ``destructive_guard: on|off`` when gstack is installed."""
    path = config_path()
    if not path.parent.is_dir():
        return False
    value = "on" if enabled else "off"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        text = ""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if re.match(rf"^\s*{_KEY}\s*:", line):
            lines[index] = f"{_KEY}: {value}"
            break
    else:
        lines.append(f"{_KEY}: {value}")
    try:
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        return False
    return True
