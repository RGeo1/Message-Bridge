"""Local Claude Code session adapter.

Hooks POST lifecycle events to the loopback control server. Permission and plan
requests reuse ClaudeHost's card/wait methods, so local sessions get the same
Feishu cards as bridge-hosted sessions. MCP `ask_user` calls also land here.
"""

from __future__ import annotations

import asyncio
import dataclasses
import re
import threading
from pathlib import Path
from typing import Any

from claude_agent_sdk import PermissionResultAllow

from .claude_host import ClaudeHost
from .config import Config
from .feishu import FeishuTransport
from .progress import ProgressController, ProgressReporter
from .router import summarize_tool_input
from .sessions import PendingBroker, PendingStore

SAFE_TOOLS = {
    "Read",
    "Glob",
    "Grep",
    "LS",
    "TodoWrite",
    "ToolSearch",
    "NotebookRead",
}
EDIT_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}

ASK_REDIRECT = (
    "AskUserQuestion 在远程会话中不可用。请改用 mcp__bridge__ask_user，"
    "参数保持相同（question/options/multi_select/allow_free_text/questions）。"
)

# Destructive commands are confirmed on Feishu even in auto mode: bridge owns
# this check while remote (gstack's local guard is off in this mode).
DESTRUCTIVE_PATTERNS = [
    re.compile(r"git\s+push\b[^\n]*(--force\b|--force-with-lease\b|\s-f\b|--delete\b|\s-d\b)", re.I),
    re.compile(r"git\s+reset\s+--hard\b", re.I),
    re.compile(r"git\s+clean\s+-[a-z]*f", re.I),
    re.compile(r"git\s+branch\s+-D\b", re.I),
    re.compile(r"Remove-Item\b[^\n]*-Recurse[^\n]*-Force", re.I),
    re.compile(r"\brmdir\s+/s\b|\bdel\s+/[sq]\b", re.I),
]
RM_FLAGS = re.compile(r"\brm\s+-([a-zA-Z]+)")


def is_destructive(command: str) -> bool:
    text = command or ""
    if any(pattern.search(text) for pattern in DESTRUCTIVE_PATTERNS):
        return True
    match = RM_FLAGS.search(text)
    return bool(match and "r" in match.group(1) and "f" in match.group(1))


REMOTE_INSTRUCTION = (
    "远程 HITL 已启用：需要用户做选择时，调用 mcp__bridge__ask_user"
    "（不要使用 AskUserQuestion，它已被禁用）。"
    "需要计划审批时，先用文字给出计划，然后调用 mcp__bridge__ask_user，"
    "选项用「批准」「修改」；不要依赖 ExitPlanMode 的本地弹窗。"
    "调用 ask_user 时必须把判断所需的上下文完整放进 context 参数"
    "（方案全文/对照表/影响范围/关键数字），可到 3000 字符，"
    "不要只给摘要或缩写。"
    "同时为每个选项提供一句说明（option_descriptions，写清影响/代价/"
    "推荐度），让用户只看卡片就能判断。"
)


class HookSession:
    def __init__(
        self,
        service: "HookService",
        session_id: str,
        cwd: str,
        chat_id: str,
    ):
        label = f"{Path(cwd).name} · {session_id[:4]}"
        host_config = dataclasses.replace(
            service.config, ask_timeout_s=service.config.hook_timeout_s
        )
        self.host = ClaudeHost(
            host_config,
            Path(cwd),
            chat_id,
            service.transport,
            service.store,
            service.broker,
            display_name=label,
        )
        self.host.session_id = session_id
        self.reporter: ProgressReporter = service.progress.make_reporter(
            label, label, chat_id
        )


class HookService:
    def __init__(
        self,
        config: Config,
        transport: FeishuTransport,
        store: PendingStore,
        broker: PendingBroker,
        progress: ProgressController,
        loop: asyncio.AbstractEventLoop | None,
    ):
        self.config = config
        self.transport = transport
        self.store = store
        self.broker = broker
        self.progress = progress
        self.loop = loop
        self._lock = threading.RLock()
        self._sessions: dict[str, HookSession] = {}

    # --------------------------------------------------------------- routing

    def _session(self, payload: dict[str, Any]) -> HookSession | None:
        cwd = str(payload.get("cwd") or ".").strip()
        chat_id = self.config.explicit_chat_id_for(cwd)
        if not chat_id:
            return None
        session_id = str(payload.get("session_id") or "unknown")
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                session = HookSession(self, session_id, cwd, chat_id)
                self._sessions[session_id] = session
            return session

    def has_active_local(self, project: str | Path) -> bool:
        """True when a local Claude session for `project` is still running.

        Claude Code's on-disk registry is authoritative: the in-memory map can
        hold a stale entry when a session exits without firing Stop.
        """
        from .peer_session import PeerError, list_sessions

        try:
            return bool(list_sessions(project))
        except PeerError:
            pass
        try:
            target = Path(project).resolve()
        except OSError:
            return False
        with self._lock:
            sessions = list(self._sessions.values())
        for session in sessions:
            try:
                if Path(session.host.project_dir).resolve() == target:
                    return True
            except OSError:
                continue
        return False

    def _run(self, coro: Any) -> Any:
        if self.loop is None:
            raise RuntimeError("bridge loop is not bound")
        future = asyncio.run_coroutine_threadsafe(coro, self.loop)
        return future.result(timeout=self.config.hook_timeout_s + 30)

    # --------------------------------------------------------------- events

    def handle(self, event: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            if event == "PreToolUse":
                return self._pretooluse(payload)
            if event == "MCPAsk":
                return self._ask(payload)
            if event == "UserPromptSubmit":
                cwd = str(payload.get("cwd") or ".")
                if not self.config.explicit_chat_id_for(cwd):
                    return {"action": "fallback"}
                return {"additionalContext": REMOTE_INSTRUCTION}
            if event in {"SessionStart", "PostToolUse", "PostToolUseFailure", "Stop"}:
                return self._progress(event, payload)
        except Exception as exc:
            print(f"[bridge] hook {event} failed: {exc}", flush=True)
        return {"action": "fallback"}

    def _pretooluse(self, payload: dict[str, Any]) -> dict[str, Any]:
        tool = str(payload.get("tool_name") or "")
        mode = str(payload.get("permission_mode") or "default")
        tool_input = payload.get("tool_input")
        if not isinstance(tool_input, dict):
            tool_input = {}
        command = str(tool_input.get("command") or "")
        if is_destructive(command):
            session = self._session(payload)
            if session is not None:
                summary, _ = summarize_tool_input(tool, tool_input)
                result = self._run(
                    session.host._ask_permission(tool, summary, tool_input)
                )
                if isinstance(result, PermissionResultAllow):
                    return {"action": "allow", "reason": "用户在飞书允许了破坏性操作"}
                return {
                    "action": "deny",
                    "reason": getattr(result, "message", "")
                    or "用户在飞书拒绝了破坏性操作。",
                }
        if self.config.hook_respect_permission_mode:
            if mode in {"auto", "bypassPermissions", "dontAsk"}:
                return {"action": "fallback"}
            if mode == "acceptEdits" and tool in EDIT_TOOLS:
                return {"action": "fallback"}
        if tool in SAFE_TOOLS:
            return {"action": "fallback"}
        if tool == "AskUserQuestion":
            return {"action": "deny", "reason": ASK_REDIRECT}
        if tool == "mcp__bridge__ask_user":
            return {"action": "allow", "reason": "bridge ask_user"}

        session = self._session(payload)
        if session is None:
            return {"action": "fallback"}
        tool_input = payload.get("tool_input")
        if not isinstance(tool_input, dict):
            tool_input = {}

        if tool == "ExitPlanMode":
            result = self._run(session.host._ask_plan(tool_input))
            if isinstance(result, PermissionResultAllow):
                return {"action": "allow", "reason": "计划已批准"}
            return {
                "action": "deny",
                "reason": getattr(result, "message", "") or "用户拒绝了这个计划。",
            }

        summary, _ = summarize_tool_input(tool, tool_input)
        print(
            f"[bridge] hook permission tool={tool} mode={mode} "
            f"session={str(payload.get('session_id') or '')[:8]}",
            flush=True,
        )
        result = self._run(
            session.host._ask_permission(tool, summary, tool_input)
        )
        if isinstance(result, PermissionResultAllow):
            return {"action": "allow", "reason": "用户在飞书允许了操作"}
        return {
            "action": "deny",
            "reason": getattr(result, "message", "") or "用户在飞书拒绝了操作。",
        }

    def _ask(self, payload: dict[str, Any]) -> dict[str, Any]:
        session = self._session(payload)
        if session is None:
            return {"text": "（项目未绑定飞书群，请在本地回答）"}
        result = self._run(
            session.host._ask_user(
                str(payload.get("question") or ""),
                [str(item) for item in (payload.get("options") or [])],
                multi_select=bool(payload.get("multi_select")),
                allow_free_text=bool(payload.get("allow_free_text")),
                questions=payload.get("questions") or [],
                context=str(payload.get("context") or ""),
                descriptions=[
                    str(item) for item in (payload.get("option_descriptions") or [])
                ],
            )
        )
        try:
            text = str(result["content"][0]["text"])
        except (KeyError, IndexError, TypeError):
            text = str(result)
        return {"text": text}

    def _progress(self, event: str, payload: dict[str, Any]) -> dict[str, Any]:
        session = self._session(payload)
        if session is None:
            return {"action": "fallback"}
        if event == "SessionStart":
            session.reporter.start()
        elif event in {"PostToolUse", "PostToolUseFailure"}:
            tool = str(payload.get("tool_name") or "")
            if tool not in {"mcp__bridge__ask_user"}:
                tool_input = payload.get("tool_input")
                session.reporter.milestone(
                    tool, tool_input if isinstance(tool_input, dict) else {}
                )
        elif event == "Stop":
            detail = str(payload.get("last_assistant_message") or "")
            session.reporter.finish(False, detail)
            with self._lock:
                self._sessions.pop(str(payload.get("session_id") or "unknown"), None)
        return {"action": "ok"}
