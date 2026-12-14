"""Loopback-only control channel for a running `bridge serve` process.

The server binds 127.0.0.1 and requires the token written to
`<state>/control.json`. `bridge start` / `bridge sessions` are thin clients.
"""

from __future__ import annotations

import json
import secrets
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from .config import Config
from .session_manager import SessionManager

CONTROL_FILE = "control.json"
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def control_path(state_dir: Path) -> Path:
    return Path(state_dir) / CONTROL_FILE


def _write_control(state_dir: Path, port: int, token: str) -> None:
    path = control_path(state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"port": port, "token": token}, indent=2), encoding="utf-8"
    )
    try:
        path.chmod(0o600)
    except OSError:
        pass


def read_control(state_dir: Path) -> dict[str, Any]:
    path = control_path(state_dir)
    if not path.is_file():
        raise SystemExit(
            f"没有找到 {path}。先运行 `python -m bridge.main serve`，再用 `start`。"
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"无法读取控制文件 {path}: {exc}") from exc
    if not data.get("port") or not data.get("token"):
        raise SystemExit(f"控制文件 {path} 不完整。")
    return data


class ControlServer:
    def __init__(
        self,
        state_dir: Path,
        config: Config,
        manager: SessionManager,
        host: str = "127.0.0.1",
        port: int = 8765,
        on_shutdown: Callable[[], None] | None = None,
    ):
        if host not in LOOPBACK_HOSTS:
            raise ValueError("control server 只能绑定 loopback")
        self.state_dir = Path(state_dir)
        self.config = config
        self.manager = manager
        self.host = host
        self.port = port
        self.token = secrets.token_hex(16)
        self.on_shutdown = on_shutdown
        self.httpd: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None

    def start(self) -> int:
        handler = self._handler()
        self.httpd = ThreadingHTTPServer((self.host, self.port), handler)
        self.httpd.bridge_token = self.token  # type: ignore[attr-defined]
        self.httpd.bridge_manager = self.manager  # type: ignore[attr-defined]
        self.httpd.bridge_config = self.config  # type: ignore[attr-defined]
        self.httpd.bridge_on_shutdown = self.on_shutdown  # type: ignore[attr-defined]
        self.port = int(self.httpd.server_address[1])
        _write_control(self.state_dir, self.port, self.token)
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, name="bridge-control", daemon=True
        )
        self.thread.start()
        return self.port

    def stop(self) -> None:
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()
        if self.thread is not None:
            self.thread.join(timeout=5)
        control_path(self.state_dir).unlink(missing_ok=True)

    def _handler(self):
        class Handler(BaseHTTPRequestHandler):
            server_version = "FeishuBridge/0.1"

            def log_message(self, *_args) -> None:  # quiet
                return

            def _send(self, status: int, payload: dict[str, Any]) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _auth(self) -> bool:
                return self.headers.get("X-Bridge-Token") == self.server.bridge_token  # type: ignore[attr-defined]

            def do_GET(self) -> None:  # noqa: N802
                if not self._auth():
                    self._send(401, {"error": "unauthorized"})
                    return
                if self.path == "/health":
                    self._send(200, {"ok": True})
                    return
                if self.path == "/sessions":
                    self._send(200, {"sessions": self.server.bridge_manager.list()})  # type: ignore[attr-defined]
                    return
                if self.path == "/status":
                    manager = self.server.bridge_manager  # type: ignore[attr-defined]
                    config = self.server.bridge_config  # type: ignore[attr-defined]
                    self._send(
                        200,
                        {
                            "state_dir": str(config.state_dir),
                            "projects": config.project_chats,
                            "sessions": manager.list(),
                            "pending": len(manager.store.open_items()),
                        },
                    )
                    return
                self._send(404, {"error": "not found"})

            def do_POST(self) -> None:  # noqa: N802
                if not self._auth():
                    self._send(401, {"error": "unauthorized"})
                    return
                if self.path == "/shutdown":
                    callback = self.server.bridge_on_shutdown  # type: ignore[attr-defined]
                    self._send(202, {"ok": True})
                    if callback is not None:
                        callback()
                    else:
                        threading.Thread(
                            target=self.server.shutdown, daemon=True  # type: ignore[attr-defined]
                        ).start()
                    return
                if self.path != "/sessions":
                    self._send(404, {"error": "not found"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    payload = json.loads(self.rfile.read(length) or b"{}")
                except (ValueError, OSError):
                    self._send(400, {"error": "invalid json"})
                    return
                project = str(payload.get("project") or "").strip()
                prompt = str(payload.get("prompt") or "").strip()
                permission_mode = str(payload.get("permission_mode") or "default")
                if not project or not prompt:
                    self._send(400, {"error": "project and prompt are required"})
                    return
                try:
                    record = self.server.bridge_manager.submit(  # type: ignore[attr-defined]
                        project, prompt, permission_mode
                    )
                except Exception as exc:
                    self._send(400, {"error": str(exc)})
                    return
                self._send(202, record)

        return Handler


def request(
    state_dir: Path,
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    timeout: float = 5.0,
) -> tuple[int, dict[str, Any]]:
    info = read_control(state_dir)
    url = f"http://127.0.0.1:{info['port']}{path}"
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "X-Bridge-Token": str(info["token"]),
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            return response.status, json.loads(raw or "{}")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            return exc.code, json.loads(raw or "{}")
        except ValueError:
            return exc.code, {"error": raw}
    except (urllib.error.URLError, OSError):
        return 0, {"error": "bridge serve 没有在运行（控制端口不可达）"}
