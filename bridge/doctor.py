"""Readiness self-check: can the bridge deliver remote HITL right now?

`feishu-bridge doctor` answers the question "can I leave the computer?" with a
short list of checks that mirror the real failure modes seen in practice:
missing credentials, empty whitelist, unbound project, serve not running, an
unclean previous serve exit, hooks/MCP not installed for remote mode, and
autostart off (no self-healing after a reboot or crash).
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import autostart as autostart_mod
from .config import Config, normalize_project
from .hooks_install import list_projects
from .mode import load_mode
from .serve_status import previous_exit_note, read_status
from .serve_utils import serve_healthy

OK = "ok"
WARN = "warn"
FAIL = "fail"

_MARKS = {OK: "[ok]  ", WARN: "[warn]", FAIL: "[fail]"}


@dataclass
class Check:
    name: str
    status: str
    detail: str


@dataclass
class DoctorReport:
    checks: list[Check] = field(default_factory=list)
    remote_enabled: bool = True

    @property
    def failures(self) -> list[Check]:
        return [check for check in self.checks if check.status == FAIL]

    @property
    def warnings(self) -> list[Check]:
        return [check for check in self.checks if check.status == WARN]

    @property
    def exit_code(self) -> int:
        return 1 if self.failures else 0

    def verdict(self) -> str:
        if self.failures:
            return (
                f"还不能离开：{len(self.failures)} 项失败、"
                f"{len(self.warnings)} 项警告"
            )
        if not self.remote_enabled:
            return "远程模式未开启：卡片不会送达，离开前先运行 feishu-bridge remote on"
        if self.warnings:
            return f"基本可用：{len(self.warnings)} 项警告（不阻塞，建议处理）"
        return "可以离开电脑：全部检查通过"

    def render(self) -> str:
        lines = [
            f"{_MARKS[check.status]} {check.name:<12} {check.detail}"
            for check in self.checks
        ]
        lines.append("")
        lines.append(self.verdict())
        return "\n".join(lines)

    def to_json(self) -> list[dict[str, str]]:
        return [
            {"name": check.name, "status": check.status, "detail": check.detail}
            for check in self.checks
        ]


def collect_checks(
    config: Config,
    project: str | Path,
    *,
    health: bool | None = None,
    mode: str | None = None,
    hook_projects: list[str] | None = None,
    autostart_enabled: bool | None = None,
) -> DoctorReport:
    """Collect readiness checks. Injected values let tests avoid the network.

    Passing ``None`` for an argument means "probe it for real".
    """
    target = Path(project).expanduser().resolve()
    if health is None:
        health = serve_healthy(config)
    if mode is None:
        mode = load_mode(config.state_dir)
    if hook_projects is None:
        hook_projects = list_projects(config.state_dir)
    probed_autostart = autostart_enabled is None
    if autostart_enabled is None:
        autostart_enabled = autostart_mod.enabled(config.state_dir)

    report = DoctorReport(remote_enabled=mode == "remote")

    have_creds = bool(config.app_id and config.app_secret)
    report.checks.append(
        Check(
            "凭证",
            OK if have_creds else FAIL,
            "FEISHU_APP_ID / FEISHU_APP_SECRET 已配置"
            if have_creds
            else "缺少 FEISHU_APP_ID 或 FEISHU_APP_SECRET",
        )
    )

    operators = len(config.allowed_open_ids)
    if operators:
        whitelist_state = OK
        whitelist_detail = f"{operators} 个 open_id"
    elif mode == "remote":
        whitelist_state = FAIL
        whitelist_detail = "白名单为空：远程模式下所有消息和卡片操作都会被拒绝"
    else:
        whitelist_state = WARN
        whitelist_detail = "白名单为空，所有操作会被拒绝"
    report.checks.append(
        Check("白名单", whitelist_state, whitelist_detail)
    )

    chat_id = config.explicit_chat_id_for(target)
    report.checks.append(
        Check(
            "群绑定",
            OK if chat_id else FAIL,
            f"已绑定 {chat_id}" if chat_id else f"项目未绑定飞书群：{target}",
        )
    )

    report.checks.append(
        Check(
            "serve",
            OK if health else FAIL,
            "运行中"
            if health
            else "未运行：卡片无法送达。运行 feishu-bridge serve 或 remote on",
        )
    )

    exit_note = previous_exit_note(config.state_dir)
    if exit_note:
        exit_state, exit_detail = WARN, exit_note
    elif read_status(config.state_dir) is None:
        exit_state, exit_detail = OK, "无退出记录（尚未运行或旧版本）"
    else:
        exit_state, exit_detail = OK, "正常"
    report.checks.append(Check("上次退出", exit_state, exit_detail))

    report.checks.append(
        Check(
            "模式",
            OK if mode == "remote" else WARN,
            "remote（远程 HITL 开启）"
            if mode == "remote"
            else "local（远程未开启）：离开前先运行 feishu-bridge remote on",
        )
    )

    if mode == "remote":
        installed = any(
            _same_path(path, target) for path in hook_projects
        )
        report.checks.append(
            Check(
                "hooks",
                OK if installed else FAIL,
                "已为本项目安装"
                if installed
                else "本项目未安装 hooks：feishu-bridge hooks install --project .",
            )
        )
        mcp_ok = _has_bridge_mcp(target)
        report.checks.append(
            Check(
                "MCP",
                OK if mcp_ok else FAIL,
                ".mcp.json 含 bridge 服务"
                if mcp_ok
                else "缺少 .mcp.json 的 bridge 服务：ask_user 不可用",
            )
        )
        deny_ok = _ask_user_denied(target)
        report.checks.append(
            Check(
                "原生弹窗",
                OK if deny_ok else WARN,
                "AskUserQuestion 已禁用"
                if deny_ok
                else "未禁用 AskUserQuestion；需重启会话使 deny 生效",
            )
        )

    if probed_autostart and not autostart_mod.available():
        autostart_detail = "此环境不支持开机自启（仅 Windows）"
        autostart_status_value = WARN
    elif autostart_enabled:
        autostart_detail = "已开启（仅登录时启动，运行中崩溃不会自愈）"
        autostart_status_value = OK
    else:
        autostart_detail = (
            "未开启：登录后不会自动启动 serve，崩溃后也不会自愈"
            "（feishu-bridge autostart on）"
        )
        autostart_status_value = WARN
    report.checks.append(
        Check("autostart", autostart_status_value, autostart_detail)
    )

    failed, last_failed = _recent_send_failed(config.state_dir)
    report.checks.append(
        Check(
            "发送失败",
            OK if not failed else WARN,
            f"近 24 小时无失败（扫描最近 {_SCAN_TAIL_LINES} 条事件）"
            if not failed
            else (
                f"近 24 小时 {failed} 次发送失败（最近 {last_failed}；"
                f"扫描最近 {_SCAN_TAIL_LINES} 条事件）"
            ),
        )
    )

    return report


def _same_path(left: str, right: Path) -> bool:
    try:
        return normalize_project(left) == normalize_project(right)
    except (OSError, ValueError):
        return False


def _has_bridge_mcp(project: Path) -> bool:
    try:
        data = json.loads((project / ".mcp.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    servers = data.get("mcpServers") if isinstance(data, dict) else None
    if not isinstance(servers, dict):
        return False
    bridge = servers.get("bridge")
    return isinstance(bridge, dict) and bool(bridge.get("command"))


def _ask_user_denied(project: Path) -> bool:
    try:
        data = json.loads(
            (project / ".claude" / "settings.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return False
    permissions = data.get("permissions") if isinstance(data, dict) else None
    deny = permissions.get("deny") if isinstance(permissions, dict) else None
    return isinstance(deny, list) and "AskUserQuestion" in deny


_SCAN_TAIL_LINES = 500


def _recent_send_failed(
    state_dir: Path, *, window_s: float = 86400.0, tail_lines: int = _SCAN_TAIL_LINES
) -> tuple[int, str | None]:
    """Count `send_failed` events in the last 24h tail of events.jsonl.

    Older failures are ignored: they predate whatever the user is about to
    rely on, and reporting them would train people to ignore the warning.
    """
    path = Path(state_dir) / "events.jsonl"
    try:
        with path.open("rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            handle.seek(max(0, size - 256 * 1024))
            raw = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return 0, None
    cutoff = time.time() - window_s
    count = 0
    last_failed: str | None = None
    for line in raw.splitlines()[-tail_lines:]:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") != "send_failed":
            continue
        try:
            ts = float(event.get("ts") or 0)
        except (TypeError, ValueError):
            continue
        if ts < cutoff:
            continue
        count += 1
        try:
            last_failed = time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
        except (OSError, OverflowError):
            last_failed = "未知时间"
    return count, last_failed
