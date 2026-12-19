"""Start/check the local bridge serve process."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .config import Config
from .control import request as control_request


def serve_healthy(config: Config) -> bool:
    try:
        status, _ = control_request(
            config.state_dir, "GET", "/health", timeout=1.0
        )
    except SystemExit:
        return False
    except Exception:
        return False
    return status == 200


def wait_stopped(config: Config, timeout_s: float = 10.0) -> bool:
    from .control import control_path

    deadline = time.time() + max(1.0, timeout_s)
    while time.time() < deadline:
        if not serve_healthy(config) and not control_path(config.state_dir).is_file():
            return True
        time.sleep(0.5)
    return False


DEFAULT_WAIT_S = 25.0


def ensure_serve(config: Config, wait_s: float = DEFAULT_WAIT_S) -> bool:
    if serve_healthy(config):
        return True
    config.state_dir.mkdir(parents=True, exist_ok=True)
    log_path = config.state_dir / "serve.log"
    kwargs: dict[str, Any] = {}
    if os.name == "nt":
        # CREATE_NO_WINDOW keeps serve fully hidden; DETACHED_PROCESS still
        # produced a visible console window on Windows 11.
        kwargs["creationflags"] = 0x08000000 | 0x00000200
    else:
        kwargs["start_new_session"] = True
    with log_path.open("a", encoding="utf-8") as log:
        proc = subprocess.Popen(
            [sys.executable, "-m", "bridge.main", "serve"],
            cwd=str(Path.cwd()),
            stdout=log,
            stderr=subprocess.STDOUT,
            **kwargs,
        )
    deadline = time.time() + max(2.0, wait_s)
    while time.time() < deadline:
        time.sleep(0.5)
        if serve_healthy(config):
            return True
        if proc.poll() is not None:
            # The child exited (bad credentials, port taken, crash): waiting
            # longer only delays the error the user needs to see.
            return False
    return False
