"""Adaptive progress reporting for Feishu.

Progress is event-driven, not timer-driven:

- auto (default): only while the local user is away (keyboard/mouse idle) and
  a per-session gap has elapsed. The gap backs off 1.5x after each card sent
  without any phone interaction, and resets when the user taps a card or sends
  a message. This keeps the phone quiet while the user is working locally.
- milestones: send on each tool milestone (with a small anti-flood gap).
- interval: fixed interval, for users who explicitly want it.
- off: no start/progress/finish cards.

Preferences set via `/progress` persist in the state directory and override
config.toml until reset.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import activity
from .config import PROGRESS_MODES, PROGRESS_STYLES, Config
from .feishu import FeishuTransport
from .redact import redact_secrets
from .router import MAX_CARD_DETAIL, progress_card, summarize_tool_input

PREFS_FILE_NAME = "progress-prefs.json"
MILESTONE_MIN_GAP_S = 10.0
BACKOFF_FACTOR = 1.5
TEXT_CHUNK_CHARS = 3500


def text_chunks(text: str, size: int = TEXT_CHUNK_CHARS) -> list[str]:
    """Split text into Feishu-sized chunks, preferring newline boundaries."""
    chunks: list[str] = []
    remaining = text
    while remaining:
        if len(remaining) <= size:
            chunks.append(remaining)
            break
        cut = remaining.rfind("\n", 0, size)
        if cut < size // 2:
            cut = size
        else:
            cut += 1  # keep the newline with this chunk
        chunks.append(remaining[:cut])
        remaining = remaining[cut:]
    return chunks


@dataclass
class ProgressPrefs:
    path: Path
    mode: str | None = None
    style: str | None = None
    updated_at: float = 0.0

    @classmethod
    def load(cls, path: Path) -> "ProgressPrefs":
        prefs = cls(path=Path(path))
        if not prefs.path.is_file():
            return prefs
        try:
            data = json.loads(prefs.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return prefs
        if not isinstance(data, dict):
            return prefs
        mode = str(data.get("mode") or "").strip().lower()
        style = str(data.get("style") or "").strip().lower()
        prefs.mode = mode if mode in PROGRESS_MODES else None
        prefs.style = style if style in PROGRESS_STYLES else None
        try:
            prefs.updated_at = float(data.get("updated_at") or 0.0)
        except (TypeError, ValueError):
            prefs.updated_at = 0.0
        return prefs

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.updated_at = time.time()
        payload = {
            "mode": self.mode,
            "style": self.style,
            "updated_at": self.updated_at,
        }
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(tmp, self.path)

    def reset(self) -> None:
        self.path.unlink(missing_ok=True)
        self.mode = None
        self.style = None
        self.updated_at = 0.0


class ProgressController:
    def __init__(
        self,
        config: Config,
        *,
        clock: Callable[[], float] = time.monotonic,
        idle_seconds: Callable[[], float | None] | None = None,
    ):
        self.config = config
        self.transport: FeishuTransport | None = None
        self.clock = clock
        self.idle_seconds = idle_seconds or activity.seconds_since_last_input
        self.prefs = ProgressPrefs.load(config.state_dir / PREFS_FILE_NAME)
        self._interaction_at = 0.0
        self._lock = threading.RLock()

    # ------------------------------------------------------------- lifecycle

    def attach(self, transport: FeishuTransport) -> None:
        self.transport = transport

    def make_reporter(
        self,
        project_name: str,
        label: str,
        chat_id: str,
        session_key: str | None = None,
    ) -> "ProgressReporter":
        if self.transport is None:
            raise RuntimeError("ProgressController.attach() must be called first")
        return ProgressReporter(self, project_name, label, chat_id, session_key)

    # --------------------------------------------------------------- prefs

    @property
    def mode(self) -> str:
        with self._lock:
            return self.prefs.mode or self.config.progress_mode

    @property
    def style(self) -> str:
        with self._lock:
            return self.prefs.style or self.config.progress_style

    @property
    def mode_source(self) -> str:
        with self._lock:
            return "偏好" if self.prefs.mode else "config"

    @property
    def style_source(self) -> str:
        with self._lock:
            return "偏好" if self.prefs.style else "config"

    def set_mode(self, mode: str) -> None:
        mode = str(mode or "").strip().lower()
        if mode not in PROGRESS_MODES:
            raise ValueError(f"unsupported progress mode: {mode}")
        with self._lock:
            self.prefs.mode = mode
            self.prefs.save()

    def set_style(self, style: str) -> None:
        style = str(style or "").strip().lower()
        if style not in PROGRESS_STYLES:
            raise ValueError(f"unsupported progress style: {style}")
        with self._lock:
            self.prefs.style = style
            self.prefs.save()

    def reset(self) -> None:
        with self._lock:
            self.prefs.reset()

    # --------------------------------------------------------- interaction

    def note_interaction(self) -> None:
        with self._lock:
            self._interaction_at = self.clock()

    def last_interaction(self) -> float:
        with self._lock:
            return self._interaction_at

    def status_text(self) -> str:
        config = self.config
        return (
            f"进度模式：{self.mode}（来源：{self.mode_source}）\n"
            f"风格：{self.style}（来源：{self.style_source}）\n"
            f"interval 间隔：{int(config.progress_interval_s)}s\n"
            f"auto：空闲阈值 {int(config.progress_active_idle_s)}s，"
            f"最小间隔 {int(config.progress_min_gap_s)}s，"
            f"最大间隔 {int(config.progress_max_gap_s)}s"
        )


class ProgressReporter:
    def __init__(
        self,
        controller: ProgressController,
        project_name: str,
        label: str,
        chat_id: str,
        session_key: str | None = None,
    ):
        self.controller = controller
        self.transport = controller.transport
        self.project_name = project_name
        self.label = label
        self.chat_id = chat_id
        self.session_key = session_key
        now = controller.clock()
        self.started_at = now
        self.last_sent = now
        self.tool_count = 0
        self.actions: deque[str] = deque(maxlen=3)
        self.current_gap = controller.config.progress_min_gap_s
        self._last_interaction_sent = controller.last_interaction()
        self._started = False
        self._progress_sent = False

    # ------------------------------------------------------------- events

    def start(self) -> bool:
        if self.controller.mode == "off":
            return False
        card = progress_card(
            self.project_name,
            self.label,
            "已启动",
            0.0,
            [],
            0,
            style=self.controller.style,
            template="blue",
            title_prefix="已启动",
            session_key=self.session_key,
        )
        try:
            self.transport.send_card(self.chat_id, card)  # type: ignore[union-attr]
        except Exception as exc:
            print(f"[bridge] progress start card failed: {exc}", flush=True)
            return False
        self._started = True
        self.last_sent = self.controller.clock()
        print(f"[bridge] progress started mode={self.controller.mode}", flush=True)
        return True

    def milestone(self, tool: str, input_data: dict | None = None) -> bool:
        self.tool_count += 1
        summary, _ = summarize_tool_input(tool, input_data or {})
        action = f"{tool}: {summary}" if summary else str(tool)
        self.actions.append(action)

        mode = self.controller.mode
        if mode == "off":
            return False

        now = self.controller.clock()
        config = self.controller.config
        if mode == "milestones":
            gap = 0.0 if not self._progress_sent else MILESTONE_MIN_GAP_S
        elif mode == "interval":
            gap = config.progress_interval_s
        else:  # auto
            idle = self.controller.idle_seconds()
            if idle is not None and idle < config.progress_active_idle_s:
                return False
            if self.controller.last_interaction() > self._last_interaction_sent:
                self.current_gap = config.progress_min_gap_s
            gap = self.current_gap

        if now - self.last_sent < gap:
            return False

        card = progress_card(
            self.project_name,
            self.label,
            "运行中",
            now - self.started_at,
            list(self.actions),
            self.tool_count,
            style=self.controller.style,
            template="blue",
            session_key=self.session_key,
        )
        try:
            self.transport.send_card(self.chat_id, card)  # type: ignore[union-attr]
        except Exception as exc:
            print(f"[bridge] progress card failed: {exc}", flush=True)
            return False

        self.last_sent = now
        self._progress_sent = True
        print(
            f"[bridge] progress sent mode={mode} tools={self.tool_count} "
            f"gap={int(gap)}s",
            flush=True,
        )
        if mode == "auto":
            interaction = self.controller.last_interaction()
            if interaction > self._last_interaction_sent:
                self.current_gap = config.progress_min_gap_s
            else:
                self.current_gap = min(
                    config.progress_max_gap_s, self.current_gap * BACKOFF_FACTOR
                )
            self._last_interaction_sent = interaction
        return True

    def finish(self, is_error: bool, detail: str = "") -> bool:
        if self.controller.mode == "off":
            return False
        state = "出错" if is_error else "完成"
        long_detail = len(detail) > MAX_CARD_DETAIL
        card_detail = "完整回复较长，已分条发送。" if long_detail else detail
        card = progress_card(
            self.project_name,
            self.label,
            state,
            self.controller.clock() - self.started_at,
            list(self.actions),
            self.tool_count,
            style=self.controller.style,
            detail=card_detail,
            template="red" if is_error else "green",
            title_prefix=state,
        )
        try:
            self.transport.send_card(self.chat_id, card)  # type: ignore[union-attr]
        except Exception as exc:
            print(f"[bridge] progress finish card failed: {exc}", flush=True)
            return False
        self.last_sent = self.controller.clock()
        print(f"[bridge] progress finished error={is_error}", flush=True)
        if long_detail:
            safe_detail, _ = redact_secrets(detail)
            for chunk in text_chunks(safe_detail):
                try:
                    self.transport.send_text(self.chat_id, chunk)  # type: ignore[union-attr]
                except Exception as exc:
                    print(f"[bridge] full reply chunk failed: {exc}", flush=True)
        return True
