"""Record serve lifecycle so a later diagnosis can tell whether the previous
serve exited cleanly.

`serve` writes this file on start and on every exit path it controls. A process
killed externally (taskkill, console close, crash before the handler runs)
leaves `state == "running"`, which the next start and `feishu-bridge doctor`
report as an unclean exit. The file is advisory: it never blocks startup.
"""

from __future__ import annotations

import ctypes
import json
import os
import time
from pathlib import Path
from typing import Any

STATUS_FILE_NAME = "serve-status.json"


def status_path(state_dir: Path) -> Path:
    return Path(state_dir) / STATUS_FILE_NAME


def read_status(state_dir: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(status_path(state_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write(state_dir: Path, data: dict[str, Any]) -> None:
    path = status_path(state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def write_running(
    state_dir: Path, *, pid: int | None = None, now: float | None = None
) -> None:
    """Called by serve right after it wins the single-instance lock."""
    _write(
        state_dir,
        {
            "pid": os.getpid() if pid is None else int(pid),
            "started_at": time.time() if now is None else float(now),
            "state": "running",
        },
    )


def write_stopped(
    state_dir: Path,
    reason: str,
    *,
    clean: bool,
    now: float | None = None,
) -> None:
    """Called on every exit path serve controls: /shutdown, Ctrl+C, or crash."""
    previous = read_status(state_dir) or {}
    _write(
        state_dir,
        {
            "pid": previous.get("pid"),
            "started_at": previous.get("started_at"),
            "state": "stopped",
            "clean": bool(clean),
            "reason": str(reason),
            "stopped_at": time.time() if now is None else float(now),
        },
    )


def pid_alive(pid: int) -> bool:
    """Best-effort liveness check; a reused pid reads as alive (acceptable)."""
    if pid <= 0:
        return False
    if os.name == "nt":
        process_query_limited_information = 0x1000
        handle = ctypes.windll.kernel32.OpenProcess(
            process_query_limited_information, False, pid
        )
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        return ctypes.windll.kernel32.GetLastError() == 5  # access denied -> alive
    return _posix_alive(pid)


def _posix_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True  # exists but owned by another user
    except OSError:
        return False


def _format_ts(value: Any) -> str:
    try:
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(value)))
    except (TypeError, ValueError, OSError, OverflowError):
        return "未知时间"


def previous_exit_note(state_dir: Path) -> str | None:
    """Return a human-readable note when the previous serve did not exit cleanly."""
    status = read_status(state_dir)
    if not status:
        return None
    pid = status.get("pid")
    if status.get("state") == "running":
        if isinstance(pid, int) and pid_alive(pid):
            return None  # that instance is still alive
        started = _format_ts(status.get("started_at"))
        return (
            f"上次 serve（pid {pid}，启动于 {started}）没有记录正常退出，"
            "进程可能被强制结束或崩溃；如需排查看 serve.log。"
        )
    if status.get("clean") is False:
        return f"上次 serve 异常退出：{status.get('reason') or '未知原因'}。"
    return None
