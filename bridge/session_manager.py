"""Run multiple Claude sessions inside one bridge process.

The Feishu transport and pending store are shared; each session gets its own
ClaudeHost (SDK client) and display label. Pending ids are unique, so a card
click always resolves the session that created it.
"""

from __future__ import annotations

import asyncio
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .claude_host import ClaudeHost
from .config import Config
from .feishu import FeishuTransport
from .router import done_card
from .sessions import PendingBroker, PendingStore

PERMISSION_MODES = {
    "default",
    "plan",
    "acceptEdits",
    "bypassPermissions",
    "dontAsk",
    "auto",
}


def validate_permission_mode(mode: str) -> str:
    if mode not in PERMISSION_MODES:
        raise ValueError(f"unsupported permission_mode: {mode}")
    return mode


@dataclass
class SessionRecord:
    id: str
    project: str
    chat_id: str
    permission_mode: str
    display_name: str
    started_at: float = field(default_factory=time.time)
    session_id: str = ""
    state: str = "running"  # running | done | error | stopped
    error: str = ""
    task: asyncio.Task | None = None
    host: Any = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "project": self.project,
            "chat_id": self.chat_id,
            "permission_mode": self.permission_mode,
            "display_name": self.display_name,
            "started_at": self.started_at,
            "session_id": self.session_id,
            "state": self.state,
            "error": self.error,
        }


class SessionManager:
    MAX_RECORDS = 50

    def __init__(
        self,
        config: Config,
        transport: FeishuTransport,
        store: PendingStore,
        broker: PendingBroker,
        progress: Any = None,
    ):
        self.config = config
        self.transport = transport
        self.store = store
        self.broker = broker
        self.progress = progress
        self.loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.RLock()
        self._current: dict[str, str] = {}
        self._records: dict[str, SessionRecord] = {}

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def submit(
        self,
        project: str,
        prompt: str,
        permission_mode: str = "default",
        resume: str | None = None,
    ) -> dict[str, Any]:
        """Thread-safe entry point used by the loopback control server."""
        if self.loop is None:
            raise RuntimeError("SessionManager.bind_loop() must be called first")
        future = asyncio.run_coroutine_threadsafe(
            self._submit_async(project, prompt, permission_mode, resume), self.loop
        )
        return future.result(timeout=15)

    async def _submit_async(
        self,
        project: str,
        prompt: str,
        permission_mode: str,
        resume: str | None = None,
    ) -> dict[str, Any]:
        return self.start(project, prompt, permission_mode, resume=resume)

    def start(
        self,
        project: str,
        prompt: str,
        permission_mode: str = "default",
        resume: str | None = None,
    ) -> dict[str, Any]:
        if self.loop is None:
            raise RuntimeError("SessionManager.bind_loop() must be called first")
        permission_mode = validate_permission_mode(permission_mode)
        project_path = Path(project).expanduser().resolve()
        chat_id = self.config.chat_id_for(project_path)
        if not chat_id:
            raise ValueError(f"项目没有配置飞书群: {project_path}")

        session_id = uuid.uuid4().hex
        display_name = f"{project_path.name} · {session_id[:4]}"
        record = SessionRecord(
            id=session_id,
            project=str(project_path),
            chat_id=chat_id,
            permission_mode=permission_mode,
            display_name=display_name,
        )
        host = ClaudeHost(
            self.config,
            project_path,
            chat_id,
            self.transport,
            self.store,
            self.broker,
            permission_mode=permission_mode,
            display_name=display_name,
            progress=self.progress,
            session_key=session_id,
            on_session_id=lambda sid: setattr(record, "session_id", sid),
        )
        record.host = host
        with self._lock:
            self._records[session_id] = record
            self._current[chat_id] = session_id
            self._prune_locked()
        record.task = self.loop.create_task(self._run(record, host, prompt, resume))
        return record.to_dict()

    async def _run(
        self,
        record: SessionRecord,
        host: ClaudeHost,
        prompt: str,
        resume: str | None = None,
    ) -> None:
        try:
            record.session_id = await host.run(prompt, resume=resume)
            record.state = "done"
        except asyncio.CancelledError:
            if record.state != "stopped":
                record.state = "stopped"
            raise
        except Exception as exc:  # keep the daemon alive
            record.state = "error"
            record.error = str(exc)
            print(f"[bridge] session {record.id[:8]} failed: {exc}", flush=True)

    def list(self, include_done: bool = True) -> list[dict[str, Any]]:
        with self._lock:
            records = list(self._records.values())
        if not include_done:
            records = [item for item in records if item.state == "running"]
        return [item.to_dict() for item in sorted(records, key=lambda r: r.started_at)]

    def current(self, chat_id: str) -> dict[str, Any] | None:
        """The chat's current session: last started/resumed, or /switch target."""
        with self._lock:
            record_id = self._current.get(chat_id)
            if record_id:
                record = self._records.get(record_id)
                if record is not None:
                    return record.to_dict()
            candidates = [
                item for item in self._records.values() if item.chat_id == chat_id
            ]
        if not candidates:
            return None
        latest = max(candidates, key=lambda item: item.started_at)
        return latest.to_dict()

    def set_current(self, chat_id: str, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            record = self._records.get(str(session_id))
            if record is None or record.chat_id != chat_id:
                return None
            self._current[chat_id] = record.id
            return record.to_dict()

    def get(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            record = self._records.get(session_id)
            return record.to_dict() if record else None

    def stop(self, session_id: str) -> dict[str, Any]:
        """Stop one running session (full id or unique prefix)."""
        token = str(session_id or "").strip()
        if not token:
            raise ValueError("缺少会话 id")
        with self._lock:
            matches = [
                r
                for r in self._records.values()
                if r.id == token or r.id.startswith(token)
            ]
            if not matches:
                raise ValueError(f"找不到会话：{token}")
            if len(matches) > 1:
                raise ValueError(f"短 id 不唯一：{token}")
            record = matches[0]
            if record.state != "running":
                return record.to_dict()
            record.state = "stopped"

        sdk_id = record.session_id or (
            record.host.session_id if record.host is not None else ""
        )
        task = record.task
        if task is not None and not task.done() and self.loop is not None:
            self.loop.call_soon_threadsafe(task.cancel)
        self._finish_pendings(record, sdk_id)
        return record.to_dict()

    def _finish_pendings(self, record: SessionRecord, sdk_id: str) -> None:
        if not sdk_id:
            return
        project_name = Path(record.project).name
        for pending in self.store.open_items():
            if pending.session_id != sdk_id:
                continue
            self.store.finish(pending.id, "stopped")
            if not pending.message_id:
                continue
            try:
                self.transport.update_card(
                    pending.message_id,
                    done_card(project_name, "会话", "已停止", "用户停止了会话。"),
                )
            except Exception as exc:
                print(f"[bridge] stop card update failed: {exc}", flush=True)

    def shutdown(self) -> None:
        with self._lock:
            for record in self._records.values():
                if record.state == "running":
                    record.state = "stopped"
            tasks = [r.task for r in self._records.values() if r.task and not r.task.done()]
        for task in tasks:
            task.cancel()

    def _prune_locked(self) -> None:
        if len(self._records) <= self.MAX_RECORDS:
            return
        done = [r for r in self._records.values() if r.state != "running"]
        done.sort(key=lambda r: r.started_at)
        for record in done[: len(self._records) - self.MAX_RECORDS]:
            self._records.pop(record.id, None)
