"""One-command setup mode.

`feishu-bridge setup` starts serve with a short-lived setup state. The first
@bot sender is added to the operator whitelist automatically, then group
binding finishes setup. The window is single-operator and time-limited; after
completion, normal whitelist rules apply again.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable

SETUP_FILE_NAME = "setup-state.json"


class SetupState:
    def __init__(
        self,
        path: Path,
        *,
        clock: Callable[[], float] = time.time,
    ):
        self.path = Path(path)
        self.clock = clock
        self._lock = threading.RLock()
        self._data: dict[str, Any] = {
            "active": False,
            "created_at": 0.0,
            "expires_at": 0.0,
            "operator_open_id": "",
            "chat_id": "",
            "project": "",
        }
        self._load()

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(data, dict):
            self._data.update(data)

    def _refresh(self) -> None:
        """Re-read the file; `feishu-bridge setup` may run in another process."""
        self._load()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp, self.path)

    def start(self, ttl_s: float = 900.0) -> None:
        now = self.clock()
        with self._lock:
            self._data = {
                "active": True,
                "created_at": now,
                "expires_at": now + max(30.0, float(ttl_s)),
                "operator_open_id": "",
                "chat_id": "",
                "project": "",
            }
            self._save()

    def is_active(self) -> bool:
        with self._lock:
            self._refresh()
            if not self._data.get("active"):
                return False
            if self.clock() > float(self._data.get("expires_at") or 0):
                self._data["active"] = False
                self._save()
                return False
            return True

    def claim_operator(self, open_id: str) -> bool:
        operator = str(open_id or "").strip()
        if not operator:
            return False
        if not self.is_active():
            return False
        with self._lock:
            self._refresh()
            current = str(self._data.get("operator_open_id") or "")
            if current and current != operator:
                return False
            self._data["operator_open_id"] = operator
            self._save()
            return True

    def note_binding(self, chat_id: str, project: str) -> bool:
        """Record the first binding; return True when setup is complete."""
        with self._lock:
            self._refresh()
            if not self._data.get("active"):
                return False
            if not self._data.get("operator_open_id"):
                return False
            self._data["chat_id"] = str(chat_id or "")
            self._data["project"] = str(project or "")
            self._data["active"] = False
            self._save()
            return True

    def clear(self) -> None:
        with self._lock:
            self._data["active"] = False
            self._save()

    def describe(self) -> dict[str, Any]:
        with self._lock:
            self._refresh()
            data = dict(self._data)
        data["active"] = self.is_active()
        return data
