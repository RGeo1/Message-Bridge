"""Bridge configuration.

State lives outside the repository, under the user's local app-data directory:
    Windows: %LOCALAPPDATA%\\feishu-dev-bridge
    Other:   $XDG_STATE_HOME/feishu-dev-bridge or ~/.local/state/feishu-dev-bridge

Secrets come from environment variables or a `.env` file. Nothing here writes
to ~/.claude or any other tool's configuration.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

APP_DIR_NAME = "feishu-dev-bridge"
CONFIG_FILE_NAME = "config.toml"


def default_state_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    else:
        base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / APP_DIR_NAME


def _load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def load_env(project_dir: Path | None = None, state_dir: Path | None = None) -> None:
    """Load `.env` files without overriding real environment variables."""
    state = state_dir or default_state_dir()
    for candidate in (state / ".env", project_dir / ".env" if project_dir else None):
        if candidate is not None:
            _load_env_file(candidate)


def normalize_project(path: str | Path) -> str:
    return os.path.normcase(str(Path(path).expanduser().resolve()))


@dataclass
class Config:
    app_id: str
    app_secret: str
    state_dir: Path
    project_chats: dict[str, str] = field(default_factory=dict)
    default_chat_id: str | None = None
    allowed_open_ids: set[str] = field(default_factory=set)
    ask_timeout_s: float = 600.0
    progress_mode: str = "auto"
    progress_style: str = "compact"
    progress_interval_s: float = 60.0
    progress_active_idle_s: float = 120.0
    progress_min_gap_s: float = 60.0
    progress_max_gap_s: float = 600.0

    @property
    def config_path(self) -> Path:
        return self.state_dir / CONFIG_FILE_NAME

    def chat_id_for(self, project: str | Path) -> str | None:
        target = normalize_project(project)
        for raw_path, chat_id in self.project_chats.items():
            try:
                if normalize_project(raw_path) == target:
                    return chat_id
            except (OSError, ValueError):
                continue
        return self.default_chat_id

    def project_for_chat(self, chat_id: str) -> str | None:
        """Map an incoming message's chat back to its project root.

        One group maps to one project; if a chat is configured twice, the first
        entry in config order wins.
        """
        target = str(chat_id or "").strip()
        if not target:
            return None
        for raw_path, mapped in self.project_chats.items():
            if mapped == target:
                return raw_path
        return None

    def project_name(self, project: str | Path) -> str:
        return Path(project).resolve().name

    def require_feishu(self) -> None:
        if not self.app_id or not self.app_secret:
            raise SystemExit(
                "缺少飞书凭证：请在环境变量或 .env 中设置 "
                "FEISHU_APP_ID / FEISHU_APP_SECRET（也兼容 APP_ID / APP_SECRET）。"
            )

    def require_operator_whitelist(self) -> None:
        if not self.allowed_open_ids:
            raise SystemExit(
                "ALLOWED_OPEN_IDS 为空。请把你的飞书 open_id 加入 "
                f"{self.config_path} 或环境变量后再运行（C0 记录里已有你的 open_id）。"
            )


PROGRESS_MODES = {"auto", "off", "milestones", "interval"}
PROGRESS_STYLES = {"compact", "detailed"}


def _progress_mode(value: object) -> str:
    mode = str(value or "").strip().lower()
    return mode if mode in PROGRESS_MODES else "auto"


def _progress_style(value: object) -> str:
    style = str(value or "").strip().lower()
    return style if style in PROGRESS_STYLES else "compact"


def _progress_seconds(value: object, default: float, minimum: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, number)


def _read_toml(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise SystemExit(f"无法读取配置文件 {path}: {exc}") from exc


def load_config(project_dir: str | Path | None = None) -> Config:
    project = Path(project_dir).resolve() if project_dir else None
    state = default_state_dir()
    load_env(project, state)

    data = _read_toml(state / CONFIG_FILE_NAME)

    project_chats: dict[str, str] = {}
    for raw_path, entry in (data.get("projects") or {}).items():
        chat_id = entry.get("chat_id") if isinstance(entry, dict) else None
        if chat_id:
            project_chats[raw_path] = chat_id

    config_allowed = {
        str(item).strip()
        for item in (data.get("allowed_open_ids") or [])
        if str(item).strip()
    }
    env_allowed = {
        item.strip()
        for item in os.environ.get("ALLOWED_OPEN_IDS", "").split(",")
        if item.strip()
    }
    # The state config is authoritative when it lists operators. A stale
    # project .env must not widen access (union would only ever broaden it).
    allowed = config_allowed or env_allowed

    app_id = os.environ.get("FEISHU_APP_ID") or os.environ.get("APP_ID") or ""
    app_secret = os.environ.get("FEISHU_APP_SECRET") or os.environ.get("APP_SECRET") or ""
    default_chat_id = data.get("default_chat_id") or os.environ.get("FEISHU_CHAT_ID") or None
    min_gap = _progress_seconds(data.get("progress_min_gap_s"), 60.0, 5.0)
    max_gap = _progress_seconds(data.get("progress_max_gap_s"), 600.0, min_gap)

    return Config(
        app_id,
        app_secret,
        state,
        project_chats=project_chats,
        default_chat_id=default_chat_id,
        allowed_open_ids=allowed,
        ask_timeout_s=float(data.get("ask_timeout_s", 600)),
        progress_mode=_progress_mode(data.get("progress_mode")),
        progress_style=_progress_style(data.get("progress_style")),
        progress_interval_s=_progress_seconds(data.get("progress_interval_s"), 60.0, 5.0),
        progress_active_idle_s=_progress_seconds(
            data.get("progress_active_idle_s"), 120.0, 0.0
        ),
        progress_min_gap_s=min_gap,
        progress_max_gap_s=max(max_gap, min_gap),
    )
