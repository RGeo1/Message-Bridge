"""Bridge configuration.

State lives outside the repository, under the user's local app-data directory:
    Windows: %LOCALAPPDATA%\\feishu-dev-bridge
    Other:   $XDG_STATE_HOME/feishu-dev-bridge or ~/.local/state/feishu-dev-bridge

Secrets come from environment variables or a `.env` file. Nothing here writes
to ~/.claude or any other tool's configuration.
"""

from __future__ import annotations

import json
import os
import threading
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

APP_DIR_NAME = "feishu-dev-bridge"
CONFIG_FILE_NAME = "config.toml"
BINDINGS_FILE_NAME = "bindings.json"
OPERATORS_FILE_NAME = "operators.json"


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
    onboarding_scan: bool = True
    onboarding_scan_interval_s: float = 30.0
    hook_timeout_s: float = 1800.0
    hook_respect_permission_mode: bool = True
    dynamic_projects: dict[str, str] = field(default_factory=dict)
    bindings_path: Path | None = None
    dynamic_operators: set[str] = field(default_factory=set)
    operators_path: Path | None = None
    _lock: threading.RLock = field(
        default_factory=threading.RLock, repr=False, compare=False
    )

    @property
    def config_path(self) -> Path:
        return self.state_dir / CONFIG_FILE_NAME

    def chat_id_for(self, project: str | Path) -> str | None:
        explicit = self.explicit_chat_id_for(project)
        return explicit if explicit is not None else self.default_chat_id

    def explicit_chat_id_for(self, project: str | Path) -> str | None:
        """Return only an explicit project mapping, never default_chat_id.

        Local hooks must not route an unbound project to the default group.
        """
        target = normalize_project(project)
        for raw_path, chat_id in self.project_chats.items():
            try:
                if normalize_project(raw_path) == target:
                    return chat_id
            except (OSError, ValueError):
                continue
        return None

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

    def bind_project(
        self,
        chat_id: str,
        path: str,
        *,
        rebind: bool = False,
        is_chat_alive: Any = None,
    ) -> str:
        """Bind a group to an existing project directory.

        Dynamic bindings persist in `bindings.json` and override config.toml
        for the same chat/path on the next start.
        """
        chat = str(chat_id or "").strip()
        raw = str(path or "").strip().strip('"').strip("'")
        if not chat:
            raise ValueError("缺少群 chat_id")
        if not raw:
            raise ValueError("请填写项目开发目录")
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            raise ValueError("请填写绝对路径，例如 E:\\项目\\Python项目\\我的项目")
        try:
            resolved = candidate.resolve()
        except OSError as exc:
            raise ValueError(f"无法解析目录路径：{exc}") from exc
        if not resolved.is_dir():
            raise ValueError(f"目录不存在或不是目录：{resolved}")
        key = str(resolved)

        with self._lock:
            existing = self.project_for_chat(chat)
            if existing:
                if normalize_project(existing) == normalize_project(key):
                    return key
                if not rebind:
                    raise ValueError(
                        f"本群已绑定项目：{existing}；如需更换请用 /rebind <路径>"
                    )
            stale_paths: list[str] = []
            for raw_path, mapped in self.project_chats.items():
                if (
                    mapped != chat
                    and normalize_project(raw_path) == normalize_project(key)
                ):
                    alive = is_chat_alive(mapped) if is_chat_alive else None
                    if alive is False:
                        stale_paths.append(raw_path)
                        continue
                    raise ValueError(f"该目录已绑定到另一个群（{mapped}）")

            for raw_path in stale_paths:
                self.project_chats.pop(raw_path, None)
            if stale_paths:
                stale_keys = {
                    normalize_project(raw_path) for raw_path in stale_paths
                }
                self.dynamic_projects = {
                    project: chat_id_value
                    for project, chat_id_value in self.dynamic_projects.items()
                    if normalize_project(project) not in stale_keys
                }
                self._save_bindings()

            for raw_path, mapped in list(self.project_chats.items()):
                if mapped == chat:
                    self.project_chats.pop(raw_path, None)
            self.dynamic_projects = {
                project: chat_id_value
                for project, chat_id_value in self.dynamic_projects.items()
                if chat_id_value != chat
                and normalize_project(project) != normalize_project(key)
            }
            self.dynamic_projects[key] = chat
            self.project_chats[key] = chat
            self._save_bindings()
        return key

    def add_operator(self, open_id: str) -> None:
        """Persist an operator discovered during `feishu-bridge setup`."""
        operator = str(open_id or "").strip()
        if not operator:
            return
        with self._lock:
            if operator in self.allowed_open_ids:
                return
            self.allowed_open_ids.add(operator)
            self.dynamic_operators.add(operator)
            self._save_operators()

    def _save_operators(self) -> None:
        if self.operators_path is None:
            return
        self.operators_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.operators_path.with_name(self.operators_path.name + ".tmp")
        tmp.write_text(
            json.dumps(
                {"allowed_open_ids": sorted(self.dynamic_operators)},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        os.replace(tmp, self.operators_path)

    def _save_bindings(self) -> None:
        if self.bindings_path is None:
            return
        self.bindings_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.bindings_path.with_name(self.bindings_path.name + ".tmp")
        tmp.write_text(
            json.dumps(
                {"projects": self.dynamic_projects},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        os.replace(tmp, self.bindings_path)

    def require_operator_whitelist(self) -> None:
        if not self.allowed_open_ids:
            print(
                "[bridge] 白名单为空：所有操作都会被拒绝。"
                "在群里 @机器人 发一条消息即可获取你的 open_id，"
                "加入 allowed_open_ids 后重启 serve。",
                flush=True,
            )


PROGRESS_MODES = {"auto", "off", "milestones", "interval"}
PROGRESS_STYLES = {"compact", "detailed"}


def _progress_mode(value: object) -> str:
    mode = str(value or "").strip().lower()
    return mode if mode in PROGRESS_MODES else "auto"


def _progress_style(value: object) -> str:
    style = str(value or "").strip().lower()
    return style if style in PROGRESS_STYLES else "compact"


def _bool(value: object, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() not in {"0", "false", "no", "off"}
    return default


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


def _load_bindings(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    projects = data.get("projects") if isinstance(data, dict) else None
    if not isinstance(projects, dict):
        return {}
    return {
        str(project): str(chat_id)
        for project, chat_id in projects.items()
        if str(project).strip() and str(chat_id).strip()
    }


def _load_operators(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    raw = data.get("allowed_open_ids") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        return set()
    return {str(item).strip() for item in raw if str(item).strip()}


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

    bindings_path = state / BINDINGS_FILE_NAME
    dynamic_projects = _load_bindings(bindings_path)
    for raw_path, chat_id in dynamic_projects.items():
        for known_path, known_chat in list(project_chats.items()):
            if known_chat == chat_id or normalize_project(
                known_path
            ) == normalize_project(raw_path):
                project_chats.pop(known_path, None)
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
    operators_path = state / OPERATORS_FILE_NAME
    dynamic_operators = _load_operators(operators_path)
    allowed = (config_allowed or env_allowed) | dynamic_operators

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
        onboarding_scan=_bool(data.get("onboarding_scan"), True),
        onboarding_scan_interval_s=_progress_seconds(
            data.get("onboarding_scan_interval_s"), 30.0, 5.0
        ),
        hook_timeout_s=_progress_seconds(data.get("hook_timeout_s"), 1800.0, 60.0),
        hook_respect_permission_mode=_bool(
            data.get("hook_respect_permission_mode"), True
        ),
        dynamic_projects=dynamic_projects,
        bindings_path=bindings_path,
        dynamic_operators=dynamic_operators,
        operators_path=operators_path,
    )
