"""Onboarding fallback for groups where Feishu does not emit bot_added.

Feishu does not reliably deliver `im.chat.member.bot.added_v1` when the bot is
selected while creating a group. This scanner periodically lists the groups the
bot is in and sends a setup card to any unconfigured group it has not greeted
yet. Groups that are removed drop out of the state, so re-adding the bot works.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from .config import Config
from .feishu import FeishuTransport
from .help import setup_card

ONBOARDING_FILE_NAME = "onboarding.json"


class OnboardingState:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._sent: dict[str, float] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        raw = data.get("sent") if isinstance(data, dict) else None
        if isinstance(raw, dict):
            for chat_id, ts in raw.items():
                try:
                    self._sent[str(chat_id)] = float(ts)
                except (TypeError, ValueError):
                    continue

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(
            json.dumps({"sent": self._sent}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp, self.path)

    def should_send(self, chat_id: str) -> bool:
        with self._lock:
            return chat_id not in self._sent

    def mark_sent(self, chat_id: str) -> None:
        with self._lock:
            self._sent[chat_id] = time.time()
            self._save()

    def retain(self, chat_ids: set[str]) -> None:
        with self._lock:
            pruned = {key: value for key, value in self._sent.items() if key in chat_ids}
            if pruned != self._sent:
                self._sent = pruned
                self._save()


class OnboardingScanner:
    def __init__(
        self,
        config: Config,
        transport: FeishuTransport,
        state: OnboardingState,
        interval_s: float = 30.0,
    ):
        self.config = config
        self.transport = transport
        self.state = state
        self.interval_s = max(5.0, float(interval_s))
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self.interval_s <= 0:
            return
        self._thread = threading.Thread(
            target=self._run, name="onboarding-scan", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        # Give the long connection a moment to settle before the first scan.
        if self._stop.wait(3.0):
            return
        while not self._stop.is_set():
            try:
                self.scan()
            except Exception as exc:
                print(f"[bridge] onboarding scan failed: {exc}", flush=True)
            self._stop.wait(self.interval_s)

    def scan(self) -> int:
        chats = self.transport.list_chats()
        current = {chat["chat_id"] for chat in chats if chat.get("chat_id")}
        self.state.retain(current)
        sent = 0
        for chat in chats:
            chat_id = str(chat.get("chat_id") or "")
            if not chat_id or self.config.project_for_chat(chat_id):
                continue
            if not self.state.should_send(chat_id):
                continue
            self.transport.send_card(chat_id, setup_card())
            self.state.mark_sent(chat_id)
            sent += 1
        return sent
