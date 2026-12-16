"""Windows autostart entry for `bridge serve`.

Creates a hidden VBS launcher in the user's Startup folder that runs a
generated .cmd, which `cd`s into the project and starts `bridge serve` with
`pythonw.exe`, appending logs to the bridge state directory.

`autostart off` removes both files. Nothing outside the Startup folder and the
bridge state directory is touched.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .config import default_state_dir

VBS_NAME = "feishu-bridge.vbs"
CMD_NAME = "serve-autostart.cmd"
LOG_NAME = "serve.log"


def startup_dir() -> Path:
    if os.name != "nt":
        raise SystemExit("开机自启目前只支持 Windows。")
    appdata = os.environ.get("APPDATA")
    if not appdata:
        raise SystemExit("找不到 APPDATA，无法定位启动文件夹。")
    return (
        Path(appdata)
        / "Microsoft"
        / "Windows"
        / "Start Menu"
        / "Programs"
        / "Startup"
    )


def _pythonw() -> Path:
    executable = Path(sys.executable)
    candidate = executable.with_name("pythonw.exe")
    return candidate if candidate.exists() else executable


def _paths(state_dir: Path, start_dir: Path) -> tuple[Path, Path]:
    return state_dir / CMD_NAME, start_dir / VBS_NAME


def enable(
    project_root: Path,
    state_dir: Path | None = None,
    start_dir: Path | None = None,
    port: int = 8765,
) -> dict[str, str]:
    state = Path(state_dir or default_state_dir())
    startup = Path(start_dir or startup_dir())
    project = Path(project_root).resolve()
    if not project.is_dir():
        raise SystemExit(f"目录不存在：{project}")
    # A wheel install has no repository `bridge/` directory; only the working
    # directory matters for loading a project `.env` at startup.

    state.mkdir(parents=True, exist_ok=True)
    startup.mkdir(parents=True, exist_ok=True)
    cmd_path, vbs_path = _paths(state, startup)
    log_path = state / LOG_NAME

    cmd = (
        "@echo off\r\n"
        f'cd /d "{project}"\r\n'
        f'"{_pythonw()}" -m bridge.main serve --port {int(port)}'
        f' >> "{log_path}" 2>&1\r\n'
    )
    cmd_path.write_text(cmd, encoding="utf-8")

    vbs = (
        'Set sh = CreateObject("WScript.Shell")\r\n'
        f'sh.Run """{cmd_path}""", 0, False\r\n'
    )
    vbs_path.write_text(vbs, encoding="utf-8")

    return {
        "enabled": "true",
        "startup": str(vbs_path),
        "command": str(cmd_path),
        "log": str(log_path),
    }


def disable(state_dir: Path | None = None, start_dir: Path | None = None) -> dict[str, str]:
    state = Path(state_dir or default_state_dir())
    startup = Path(start_dir or startup_dir())
    cmd_path, vbs_path = _paths(state, startup)
    removed = []
    for path in (vbs_path, cmd_path):
        try:
            path.unlink()
            removed.append(str(path))
        except FileNotFoundError:
            pass
    return {"enabled": "false", "removed": ", ".join(removed) or "none"}


def available() -> bool:
    """Autostart only exists on Windows; safe to call from any platform."""
    try:
        startup_dir()
    except SystemExit:
        return False
    return True


def enabled(state_dir: Path | None = None, start_dir: Path | None = None) -> bool:
    """Safe probe for callers that must work off Windows (doctor, remote on)."""
    try:
        return status(state_dir, start_dir).get("enabled") == "true"
    except SystemExit:
        return False


def status(
    state_dir: Path | None = None, start_dir: Path | None = None
) -> dict[str, str]:
    state = Path(state_dir or default_state_dir())
    startup = Path(start_dir or startup_dir())
    cmd_path, vbs_path = _paths(state, startup)
    enabled = vbs_path.is_file() and cmd_path.is_file()
    return {
        "enabled": "true" if enabled else "false",
        "startup": str(vbs_path),
        "command": str(cmd_path),
    }
