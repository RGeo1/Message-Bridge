"""Pending HITL questions and their in-memory waiters.

`PendingStore` is the durable, thread-safe record (JSON on disk).
`PendingBroker` connects a Feishu callback thread to an asyncio waiter.
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class Pending:
    id: str
    kind: str  # permission | question | plan
    session_id: str
    chat_id: str
    payload: dict[str, Any]
    created_at: float
    expires_at: float
    message_id: str | None = None
    status: str = "open"  # open | claimed | done | expired | failed
    answer: Any = None
    operator: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "session_id": self.session_id,
            "chat_id": self.chat_id,
            "payload": self.payload,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "message_id": self.message_id,
            "status": self.status,
            "answer": self.answer,
            "operator": self.operator,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Pending":
        return cls(
            id=str(data["id"]),
            kind=str(data.get("kind", "question")),
            session_id=str(data.get("session_id", "")),
            chat_id=str(data.get("chat_id", "")),
            payload=dict(data.get("payload") or {}),
            created_at=float(data.get("created_at", 0)),
            expires_at=float(data.get("expires_at", 0)),
            message_id=data.get("message_id"),
            status=str(data.get("status", "open")),
            answer=data.get("answer"),
            operator=data.get("operator"),
        )


class PendingStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._items: dict[str, Pending] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for raw in data.get("items", []):
            try:
                pending = Pending.from_dict(raw)
            except (KeyError, TypeError, ValueError):
                continue
            self._items[pending.id] = pending

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        payload = {"items": [item.to_dict() for item in self._items.values()]}
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def create(
        self,
        kind: str,
        session_id: str,
        chat_id: str,
        payload: dict[str, Any],
        ttl_s: float,
    ) -> Pending:
        now = time.time()
        pending = Pending(
            id=uuid.uuid4().hex,
            kind=kind,
            session_id=session_id,
            chat_id=chat_id,
            payload=payload,
            created_at=now,
            expires_at=now + ttl_s,
        )
        with self._lock:
            self._items[pending.id] = pending
            self._save()
        return pending

    def get(self, pending_id: str) -> Pending | None:
        with self._lock:
            return self._items.get(pending_id)

    def find_open_by_message(self, message_id: str) -> Pending | None:
        """Find an open pending by the Feishu card message it was sent as.

        Card 2.0 form submits do not return the button value, so the handler
        uses the callback's `message_id` to locate the pending item.
        """
        if not message_id:
            return None
        with self._lock:
            for item in self._items.values():
                if item.status == "open" and item.message_id == message_id:
                    return item
        return None

    def set_message(self, pending_id: str, message_id: str) -> None:
        with self._lock:
            pending = self._items.get(pending_id)
            if pending is None:
                return
            pending.message_id = message_id
            self._save()

    def claim(self, pending_id: str, answer: Any, operator: str) -> Pending | None:
        """Atomically claim an open, unexpired pending item. First caller wins."""
        now = time.time()
        with self._lock:
            pending = self._items.get(pending_id)
            if pending is None:
                return None
            if pending.status != "open":
                return None
            if now > pending.expires_at:
                pending.status = "expired"
                self._save()
                return None
            pending.status = "claimed"
            pending.answer = answer
            pending.operator = operator
            self._save()
            return pending

    def toggle(self, pending_id: str, index: int) -> Pending | None:
        """Toggle one option of an open multi-select item (no claim)."""
        now = time.time()
        with self._lock:
            pending = self._items.get(pending_id)
            if (
                pending is None
                or pending.status != "open"
                or pending.kind not in ("multi", "multi_text")
            ):
                return None
            if now > pending.expires_at:
                pending.status = "expired"
                self._save()
                return None
            options = pending.payload.get("options") or []
            if index < 0 or index >= len(options):
                return None
            selected = list(pending.payload.get("selected") or [])
            if index in selected:
                selected.remove(index)
            else:
                selected.append(index)
            pending.payload["selected"] = sorted(selected)
            self._save()
            return pending

    def select_one(self, pending_id: str, index: int) -> Pending | None:
        """Select exactly one option of an open single-select item (no claim)."""
        now = time.time()
        with self._lock:
            pending = self._items.get(pending_id)
            if pending is None or pending.status != "open" or pending.kind != "single_text":
                return None
            if now > pending.expires_at:
                pending.status = "expired"
                self._save()
                return None
            options = pending.payload.get("options") or []
            if index < 0 or index >= len(options):
                return None
            pending.payload["selected"] = index
            self._save()
            return pending

    def select_question(
        self, pending_id: str, q_index: int, o_index: int
    ) -> Pending | None:
        """Update one question's selection in a multi-question card (no claim)."""
        now = time.time()
        with self._lock:
            pending = self._items.get(pending_id)
            if (
                pending is None
                or pending.status != "open"
                or pending.kind != "multi_question"
            ):
                return None
            if now > pending.expires_at:
                pending.status = "expired"
                self._save()
                return None
            questions = pending.payload.get("questions") or []
            if q_index < 0 or q_index >= len(questions):
                return None
            question = questions[q_index]
            options = question.get("options") or []
            if o_index < 0 or o_index >= len(options):
                return None
            if question.get("multi_select"):
                selected = list(question.get("selected") or [])
                if o_index in selected:
                    selected.remove(o_index)
                else:
                    selected.append(o_index)
                question["selected"] = sorted(selected)
            else:
                question["selected"] = o_index
            pending.payload["questions"] = questions
            self._save()
            return pending

    def finish(self, pending_id: str, status: str = "done") -> None:
        with self._lock:
            pending = self._items.get(pending_id)
            if pending is None:
                return
            pending.status = status
            self._save()

    def expire_if_open(self, pending_id: str) -> None:
        with self._lock:
            pending = self._items.get(pending_id)
            if pending is None or pending.status != "open":
                return
            pending.status = "expired"
            self._save()

    def open_items(self) -> list[Pending]:
        with self._lock:
            return [item for item in self._items.values() if item.status == "open"]

    def expire_open(self, status: str = "expired") -> int:
        """Mark every open item as expired (used when a new process starts)."""
        with self._lock:
            changed = 0
            for item in self._items.values():
                if item.status == "open":
                    item.status = status
                    changed += 1
            if changed:
                self._save()
            return changed


class PendingBroker:
    """Resolves an asyncio future from any thread (the Feishu ws thread)."""

    def __init__(self, store: PendingStore, loop: asyncio.AbstractEventLoop | None = None):
        self.store = store
        self.loop = loop
        self._lock = threading.Lock()
        self._waiters: dict[str, asyncio.Future[Any]] = {}

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def create(
        self,
        kind: str,
        session_id: str,
        chat_id: str,
        payload: dict[str, Any],
        ttl_s: float,
    ) -> Pending:
        pending = self.store.create(kind, session_id, chat_id, payload, ttl_s)
        if self.loop is None:
            raise RuntimeError("PendingBroker.bind_loop() must be called first")
        future: asyncio.Future[Any] = self.loop.create_future()
        with self._lock:
            self._waiters[pending.id] = future
        return pending

    async def wait(self, pending: Pending, timeout_s: float) -> Any:
        with self._lock:
            future = self._waiters.get(pending.id)
        if future is None:
            raise RuntimeError(f"no waiter registered for {pending.id}")
        try:
            return await asyncio.wait_for(future, timeout=timeout_s)
        except asyncio.TimeoutError:
            # The click may have won the race just before the deadline.
            current = self.store.get(pending.id)
            if (
                current is not None
                and current.status == "claimed"
                and current.answer is not None
            ):
                return current.answer
            self.store.expire_if_open(pending.id)
            raise
        finally:
            with self._lock:
                self._waiters.pop(pending.id, None)

    def resolve(self, pending_id: str, answer: Any, operator: str) -> Pending | None:
        pending = self.store.claim(pending_id, answer, operator)
        if pending is None:
            return None
        with self._lock:
            future = self._waiters.get(pending_id)
        if future is not None and self.loop is not None:
            self.loop.call_soon_threadsafe(_set_result, future, answer)
        return pending

    def has_waiter(self, pending_id: str) -> bool:
        with self._lock:
            return pending_id in self._waiters


def _set_result(future: asyncio.Future[Any], value: Any) -> None:
    if not future.done():
        future.set_result(value)
