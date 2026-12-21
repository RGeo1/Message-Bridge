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
import signal
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

SESSIONS_DIR = Path.home() / ".claude" / "sessions"
SUPPORTED_PEER_PROTOCOL = 1
SEND_TIMEOUT_S = 5.0
STATUS_LABELS = {
    "idle": "空闲",
    "busy": "执行中",
    "shell": "终端",
    "waiting": "等待输入",
}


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


def list_sessions(project: str | Path) -> list[dict[str, Any]]:
    """Return every interactive Claude session bound to `project`, newest first."""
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
    candidates.sort(key=lambda item: item[0], reverse=True)
    return [data for _, data in candidates]


def _ago(stamp: Any) -> str:
    try:
        seconds = float(stamp) / 1000.0
    except (TypeError, ValueError):
        return ""
    delta = max(0.0, time.time() - seconds)
    if delta < 60:
        return "刚刚"
    if delta < 3600:
        return f"{int(delta // 60)} 分钟前"
    return f"{int(delta // 3600)} 小时前"


def session_key(session: dict[str, Any]) -> str:
    """Stable identity for a running process: pid, not sessionId.

    Two processes can continue the same conversation (same sessionId) in
    different terminals; only the pid tells them apart.
    """
    pid = session.get("pid")
    if pid not in (None, ""):
        return f"pid:{pid}"
    return str(session.get("sessionId") or "")


def session_label(session: dict[str, Any]) -> str:
    name = str(session.get("name") or "").strip() or "未命名会话"
    sid = str(session.get("sessionId") or "")[:8]
    pid = session.get("pid")
    suffix = f" · {sid}" if sid else ""
    if pid not in (None, ""):
        suffix += f" · pid{pid}"
    return f"{name}{suffix}"


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def terminate(pid: Any, timeout_s: float = 10.0) -> bool:
    """Stop a local Claude process so its conversation can be resumed elsewhere."""
    try:
        target = int(pid)
    except (TypeError, ValueError):
        return False
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(target), "/T", "/F"],
                capture_output=True,
                timeout=timeout_s,
            )
        else:
            os.kill(target, signal.SIGTERM)
    except Exception:  # noqa: BLE001 - reported through the return value
        return False
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if not _pid_alive(target):
            return True
        time.sleep(0.2)
    return not _pid_alive(target)


def will_queue(session: dict[str, Any]) -> bool:
    """True when the session is not idle, so the message waits in its queue."""
    status = str(session.get("status") or "").strip().lower()
    return bool(status) and status != "idle"


def session_description(session: dict[str, Any]) -> str:
    status = str(session.get("status") or "").strip()
    status_text = STATUS_LABELS.get(status, status or "未知")
    ago = _ago(session.get("updatedAt") or session.get("statusUpdatedAt"))
    return f"{status_text} · 最近活动 {ago}" if ago else status_text


def find_session(project: str | Path) -> dict[str, Any]:
    """Return the newest interactive Claude session bound to `project`."""
    sessions = list_sessions(project)
    if not sessions:
        raise PeerError("该项目没有活跃的本地 Claude 会话")
    session = sessions[0]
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


def deliver_to(session: dict[str, Any], text: str) -> str:
    """Send `text` to one specific session; returns its label."""
    if int(session.get("peerProtocol") or 0) != SUPPORTED_PEER_PROTOCOL:
        raise PeerError(
            f"会话协议版本不支持（{session.get('peerProtocol')}，"
            f"需要 {SUPPORTED_PEER_PROTOCOL}）"
        )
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
    return session_label(session)


def deliver(project: str | Path, text: str) -> str:
    """Send `text` to the project's newest local session; returns its label."""
    return deliver_to(find_session(project), text)
