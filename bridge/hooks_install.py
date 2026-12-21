"""Install/uninstall the local-session adapter in a project.

Writes project `.claude/settings.json` and `.mcp.json` with hooks that call
`feishu-bridge hook ...` and a stdio MCP server `feishu-bridge mcp`. Existing
settings are merged and backed up; bridge-managed entries carry `_bridge_source`
so uninstall only removes them.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

SOURCE = "feishu-bridge"
MCP_NAME = "bridge"
PROJECTS_FILE = "hook-projects.json"
PERMISSION_TOOLS = (
    "Bash|PowerShell|Write|Edit|MultiEdit|NotebookEdit|"
    "WebFetch|WebSearch|ExitPlanMode|AskUserQuestion|mcp__.*"
)


def _python() -> str:
    return str(Path(sys.executable))


def _command(event: str) -> list[str]:
    # `bridge.hook` imports only config/control; `bridge.main` pulls the whole
    # SDK stack (~5s) and made every hook race the 10s timeout.
    return [
        "-m",
        "bridge.hook",
        event,
    ]


def _hook(
    event: str,
    timeout: int,
    *,
    async_: bool = False,
    status_message: str | None = None,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "type": "command",
        "command": _python(),
        "args": _command(event),
        "timeout": timeout,
        "_bridge_source": SOURCE,
    }
    if async_:
        entry["async"] = True
    if status_message:
        entry["statusMessage"] = status_message
    return entry


def _event_entries() -> dict[str, list[dict[str, Any]]]:
    return {
        "PreToolUse": [
            {
                "matcher": PERMISSION_TOOLS,
                "hooks": [
                    _hook(
                        "pretooluse",
                        1860,
                        status_message="等待权限确认…",
                    ),
                ],
                "_bridge_source": SOURCE,
            }
        ],
        "PostToolUse": [
            {
                "matcher": "*",
                "hooks": [_hook("posttooluse", 30, async_=True)],
                "_bridge_source": SOURCE,
            }
        ],
        "PostToolUseFailure": [
            {
                "matcher": "*",
                "hooks": [_hook("posttoolusefailure", 30, async_=True)],
                "_bridge_source": SOURCE,
            }
        ],
        "SessionStart": [
            {
                "hooks": [_hook("sessionstart", 10, async_=True)],
                "_bridge_source": SOURCE,
            }
        ],
        "UserPromptSubmit": [
            {
                "hooks": [_hook("userpromptsubmit", 30)],
                "_bridge_source": SOURCE,
            }
        ],
        "Stop": [
            {
                "hooks": [_hook("stop", 30)],
                "_bridge_source": SOURCE,
            }
        ],
    }


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        backup = path.with_name(
            path.name + ".bak." + time.strftime("%Y%m%d%H%M%S")
        )
        backup.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    os.replace(tmp, path)


def _projects_path(state_dir: Path) -> Path:
    return Path(state_dir) / PROJECTS_FILE


def list_projects(state_dir: Path) -> list[str]:
    return _load_projects(Path(state_dir))


def _load_projects(state_dir: Path) -> list[str]:
    try:
        data = json.loads(_projects_path(state_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    raw = data.get("projects") if isinstance(data, dict) else None
    return [str(item) for item in raw if str(item).strip()] if isinstance(raw, list) else []


def _save_projects(state_dir: Path, projects: list[str]) -> None:
    path = _projects_path(state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps({"projects": sorted(set(projects))}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(tmp, path)


def _add_project(state_dir: Path, project: Path) -> None:
    projects = _load_projects(state_dir)
    if str(project) not in projects:
        projects.append(str(project))
        _save_projects(state_dir, projects)


def _remove_project(state_dir: Path, project: Path) -> None:
    _save_projects(state_dir, [p for p in _load_projects(state_dir) if p != str(project)])


def set_ask_user_deny(project: str | Path, enabled: bool) -> None:
    root = Path(project).expanduser().resolve()
    settings_path = root / ".claude" / "settings.json"
    if not settings_path.is_file():
        return
    settings = _read_json(settings_path)
    permissions = settings.get("permissions")
    if not isinstance(permissions, dict):
        permissions = {}
    deny = permissions.get("deny")
    if not isinstance(deny, list):
        deny = []
    has = "AskUserQuestion" in deny
    if enabled and not has:
        deny.append("AskUserQuestion")
        permissions["deny"] = deny
        settings["permissions"] = permissions
        _write_json(settings_path, settings)
    elif not enabled and has:
        deny.remove("AskUserQuestion")
        if deny:
            permissions["deny"] = deny
            settings["permissions"] = permissions
        else:
            permissions.pop("deny", None)
            if permissions:
                settings["permissions"] = permissions
            else:
                settings.pop("permissions", None)
        _write_json(settings_path, settings)


def apply_mode(state_dir: Path, mode: str) -> None:
    for project in _load_projects(state_dir):
        set_ask_user_deny(project, mode == "remote")


def _strip_managed(hooks: dict[str, Any]) -> None:
    for event, entries in list(hooks.items()):
        kept = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if entry.get("_bridge_source") == SOURCE:
                continue
            inner = entry.get("hooks")
            if isinstance(inner, list):
                entry["hooks"] = [
                    hook
                    for hook in inner
                    if not (
                        isinstance(hook, dict)
                        and hook.get("_bridge_source") == SOURCE
                    )
                ]
                if not entry["hooks"]:
                    continue
            kept.append(entry)
        if kept:
            hooks[event] = kept
        else:
            hooks.pop(event, None)


def install(
    project: str | Path, state_dir: str | Path | None = None
) -> dict[str, Any]:
    from .config import default_state_dir
    from .mode import load_mode

    root = Path(project).expanduser().resolve()
    if not root.is_dir():
        raise SystemExit(f"目录不存在：{root}")
    state = Path(state_dir) if state_dir is not None else default_state_dir()
    settings_path = root / ".claude" / "settings.json"
    mcp_path = root / ".mcp.json"

    settings = _read_json(settings_path)
    hooks = settings.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        hooks = {}
        settings["hooks"] = hooks
    _strip_managed(hooks)
    for event, entries in _event_entries().items():
        hooks.setdefault(event, []).extend(entries)

    enabled = settings.get("enabledMcpjsonServers")
    if not isinstance(enabled, list):
        enabled = []
    if MCP_NAME not in enabled:
        enabled.append(MCP_NAME)
    settings["enabledMcpjsonServers"] = enabled

    mcp = _read_json(mcp_path)
    servers = mcp.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        servers = {}
        mcp["mcpServers"] = servers
    servers[MCP_NAME] = {
        "type": "stdio",
        "command": _python(),
        # Light entry: `bridge.main` pulls the SDK stack (~6.5s) and made the
        # stdio handshake race the client's startup timeout.
        "args": ["-m", "bridge.mcp_server"],
        "env": {"PYTHONIOENCODING": "utf-8"},
        "timeout": 1860000,
    }

    _write_json(settings_path, settings)
    _write_json(mcp_path, mcp)
    _add_project(state, root)
    set_ask_user_deny(root, load_mode(state) == "remote")
    return {
        "project": str(root),
        "settings": str(settings_path),
        "mcp": str(mcp_path),
        "installed": "true",
        "mode": load_mode(state),
    }


def uninstall(
    project: str | Path, state_dir: str | Path | None = None
) -> dict[str, Any]:
    from .config import default_state_dir

    root = Path(project).expanduser().resolve()
    state = Path(state_dir) if state_dir is not None else default_state_dir()
    _remove_project(state, root)
    settings_path = root / ".claude" / "settings.json"
    mcp_path = root / ".mcp.json"
    removed: list[str] = []

    if settings_path.is_file():
        settings = _read_json(settings_path)
        hooks = settings.get("hooks")
        if isinstance(hooks, dict):
            _strip_managed(hooks)
            if not hooks:
                settings.pop("hooks", None)
        enabled = settings.get("enabledMcpjsonServers")
        if isinstance(enabled, list) and MCP_NAME in enabled:
            enabled.remove(MCP_NAME)
            if not enabled:
                settings.pop("enabledMcpjsonServers", None)
        permissions = settings.get("permissions")
        if isinstance(permissions, dict):
            deny = permissions.get("deny")
            if isinstance(deny, list) and "AskUserQuestion" in deny:
                deny.remove("AskUserQuestion")
                if not deny:
                    permissions.pop("deny", None)
                if not permissions:
                    settings.pop("permissions", None)
        _write_json(settings_path, settings)
        removed.append(str(settings_path))

    if mcp_path.is_file():
        mcp = _read_json(mcp_path)
        servers = mcp.get("mcpServers")
        if isinstance(servers, dict) and MCP_NAME in servers:
            servers.pop(MCP_NAME, None)
            if not servers:
                mcp.pop("mcpServers", None)
            _write_json(mcp_path, mcp)
            removed.append(str(mcp_path))

    return {"project": str(root), "removed": ", ".join(removed) or "none"}


def status(project: str | Path) -> dict[str, Any]:
    root = Path(project).expanduser().resolve()
    settings = _read_json(root / ".claude" / "settings.json")
    mcp = _read_json(root / ".mcp.json")
    hooks = settings.get("hooks") if isinstance(settings, dict) else None
    installed = False
    if isinstance(hooks, dict):
        for entries in hooks.values():
            for entry in entries or []:
                if isinstance(entry, dict) and entry.get("_bridge_source") == SOURCE:
                    installed = True
                for hook in (entry.get("hooks") or []) if isinstance(entry, dict) else []:
                    if isinstance(hook, dict) and hook.get("_bridge_source") == SOURCE:
                        installed = True
    servers = mcp.get("mcpServers") if isinstance(mcp, dict) else None
    mcp_installed = isinstance(servers, dict) and MCP_NAME in servers
    return {
        "project": str(root),
        "hooks": "true" if installed else "false",
        "mcp": "true" if mcp_installed else "false",
    }
