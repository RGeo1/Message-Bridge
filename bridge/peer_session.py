"""Inject a message into a running local Claude Code session.

Claude Code publishes every interactive session in ``~/.claude/sessions/<pid>.json``
with a named-pipe path (``messagingSocketPath``); the bearer token lives in the
sibling ``<pid>.<hash>.key``. The pipe speaks newline-delimited JSON::

    {"type":"auth","token":"<peerToken>"}
    {"type":"user","message":{"role":"user","content":"..."}}

This is Claude Code's internal cross-session protocol (``peerProtocol: 1``), not a
public API. Failures are reported to the caller; the bridge never silently falls
back to a different session.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

SESSIONS_DIR = Path.home() / ".claude" / "sessions"
SUPPORTED_PEER_PROTOCOL = 1
SEND_TIMEOUT_S = 5.0


class PeerError(RuntimeError):
    """The local session could not be found or reached."""


def _matches(session: dict[str, Any], target: str) -> bool:
    cwd = session.get("cwd")
    if not cwd:
        return False
    try:
        return Path(str(cwd)).resolve() == Path(target).resolve()
    except OSError:
        return str(cwd).lower() == str(target).lower()


def find_session(project: str | Path) -> dict[str, Any]:
    """Return the newest interactive Claude session bound to `project`."""
    if not SESSIONS_DIR.is_dir():
        raise PeerError("未找到 Claude Code 会话登记目录")
    candidates: list[tuple[float, dict[str, Any]]] = []
    for path in SESSIONS_DIR.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or data.get("kind") != "interactive":
            continue
        if not data.get("messagingSocketPath"):
            continue
        if not _matches(data, str(project)):
            continue
        try:
            mtime = path.stat().st_mtime
        except OSError:
            mtime = 0.0
        candidates.append((mtime, data))
    if not candidates:
        raise PeerError("该项目没有活跃的本地 Claude 会话")
    candidates.sort(key=lambda item: item[0], reverse=True)
    session = candidates[0][1]
    if int(session.get("peerProtocol") or 0) != SUPPORTED_PEER_PROTOCOL:
        raise PeerError(
            f"会话协议版本不支持（{session.get('peerProtocol')}，"
            f"需要 {SUPPORTED_PEER_PROTOCOL}）"
        )
    return session


def read_token(session: dict[str, Any]) -> str:
    """Read the peer token for a session from its sibling key file."""
    pid = session.get("pid")
    if not pid:
        raise PeerError("会话缺少 pid")
    matches = sorted(SESSIONS_DIR.glob(f"{pid}.*.key"))
    if not matches:
        raise PeerError("未找到会话令牌文件")
    try:
        data = json.loads(matches[0].read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PeerError(f"会话令牌不可读：{exc}") from exc
    token = str(data.get("peerToken") or "")
    if not token:
        raise PeerError("会话令牌为空")
    return token


def _write_pipe(path: str, payload: bytes, timeout: float) -> None:
    error: list[BaseException] = []

    def run() -> None:
        try:
            fd = os.open(path, os.O_RDWR)
            try:
                os.write(fd, payload)
            finally:
                os.close(fd)
        except BaseException as exc:  # noqa: BLE001 - surfaced below
            error.append(exc)

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(timeout)
    if worker.is_alive():
        raise PeerError("连接本地会话超时")
    if error:
        raise PeerError(f"写入本地会话失败：{error[0]}")


def deliver(project: str | Path, text: str) -> str:
    """Send `text` to the project's running local session; returns its label."""
    session = find_session(project)
    token = read_token(session)
    payload = (
        json.dumps({"type": "auth", "token": token}, ensure_ascii=False)
        + "\n"
        + json.dumps(
            {"type": "user", "message": {"role": "user", "content": text}},
            ensure_ascii=False,
        )
        + "\n"
    ).encode("utf-8")
    _write_pipe(str(session["messagingSocketPath"]), payload, SEND_TIMEOUT_S)
    session_id = str(session.get("sessionId") or "")
    return session_id[:8] or "本地会话"
