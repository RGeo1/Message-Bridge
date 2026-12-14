"""Feishu callback de-duplication.

Feishu retries a callback when the response is slow; two taps produce two
event ids. The pending claim is the primary guard; this store is the second
line of defence so a retried event never re-triggers a card update.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path


class EventDeduper:
    def __init__(self, path: Path, ttl_s: float = 86400.0):
        self.path = Path(path)
        self.ttl_s = ttl_s
        self._lock = threading.RLock()
        self._seen: dict[str, float] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        now = time.time()
        for event_id, timestamp in (raw.get("seen") or {}).items():
            try:
                if now - float(timestamp) <= self.ttl_s:
                    self._seen[str(event_id)] = float(timestamp)
            except (TypeError, ValueError):
                continue

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(
            json.dumps({"seen": self._seen}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp, self.path)

    def check_and_add(self, event_id: str) -> bool:
        """Return True when the event is new; False for a retry."""
        if not event_id:
            return True
        now = time.time()
        with self._lock:
            self._seen = {
                key: ts for key, ts in self._seen.items() if now - ts <= self.ttl_s
            }
            if event_id in self._seen:
                return False
            self._seen[event_id] = now
            self._save()
            return True
