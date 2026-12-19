"""Claude Code host: owns one SDK session and turns HITL events into cards.

Design rules (see docs/decisions/2026-12-13-c2-stream-json.md):
- `can_use_tool` handles permissions and ExitPlanMode.
- A custom MCP tool `ask_user` handles questions.
- Built-in AskUserQuestion stays available but a PreToolUse hook redirects it.
- All outbound text goes through `redact_text`.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any, Callable

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    HookMatcher,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    SystemMessage,
    TextBlock,
    ThinkingBlock,
    ToolUseBlock,
    create_sdk_mcp_server,
    tool,
)

from .config import Config
from .feishu import FeishuTransport
from .progress import ProgressController
from .redact import redact_text
from .router import (
    done_card,
    multi_card,
    multi_question_card,
    multi_text_card,
    permission_card,
    plan_card,
    question_card,
    single_text_card,
    status_card,
    summarize_tool_input,
    text_card,
)
from .sessions import Pending, PendingBroker, PendingStore

ASK_SYSTEM_APPEND = """
You are running under a bridge that talks to the user through Feishu cards.
When you need a decision from the user, call the mcp__bridge__ask_user tool
with a question and 2-4 options. For multiple questions in one card, pass the
`questions` array and preserve each question's `multi_select` and
`allow_free_text` flags exactly as requested. Do not call AskUserQuestion; it is
unavailable in this headless session and will be rejected. Permission requests
and plan approval are handled by the bridge automatically.
"""

MAX_QUESTIONS = 5
MAX_OPTIONS = 5


def normalize_multi_questions(questions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate and normalize an ask_user `questions` array."""
    if not isinstance(questions, list):
        raise ValueError("questions 必须是数组")
    if len(questions) > MAX_QUESTIONS:
        raise ValueError(f"最多支持 {MAX_QUESTIONS} 个问题")
    normalized: list[dict[str, Any]] = []
    for item in questions:
        if not isinstance(item, dict):
            raise ValueError("questions 格式无效")
        question = str(item.get("question") or "").strip()
        options = [str(option) for option in (item.get("options") or [])]
        if not question or not options:
            raise ValueError("每题都需要 question 和 options")
        if len(options) > MAX_OPTIONS:
            raise ValueError(f"每题最多支持 {MAX_OPTIONS} 个选项")
        multi = bool(item.get("multi_select"))
        raw_descriptions = (
            item.get("descriptions") or item.get("option_descriptions") or []
        )
        descriptions = [str(desc or "") for desc in raw_descriptions][: len(options)]
        normalized.append(
            {
                "question": question,
                "options": options,
                "descriptions": descriptions,
                "multi_select": multi,
                "allow_free_text": bool(item.get("allow_free_text")),
                "selected": [] if multi else None,
            }
        )
    if not normalized:
        raise ValueError("questions 不能为空")
    return normalized


class ClaudeHost:
    def __init__(
        self,
        config: Config,
        project_dir: Path,
        chat_id: str,
        transport: FeishuTransport,
        store: PendingStore,
        broker: PendingBroker,
        permission_mode: str = "default",
        display_name: str | None = None,
        progress: ProgressController | None = None,
        session_key: str | None = None,
        on_session_id: Callable[[str], None] | None = None,
    ):
        self.config = config
        self.project_dir = Path(project_dir).resolve()
        self.chat_id = chat_id
        self.transport = transport
        self.store = store
        self.broker = broker
        self.permission_mode = permission_mode
        self.project_name = display_name or self.project_dir.name
        self.progress = progress
        self.reporter = None
        self.session_key = session_key
        self.on_session_id = on_session_id
        self.session_id = ""
        self._turn_text: list[str] = []

    # ------------------------------------------------------------------- run

    async def run(self, prompt: str, resume: str | None = None) -> str:
        if self.progress is not None:
            try:
                self.reporter = self.progress.make_reporter(
                    self.project_name,
                    self.project_name,
                    self.chat_id,
                    self.session_key,
                )
            except Exception as exc:
                print(f"[bridge] progress disabled: {exc}", flush=True)
                self.reporter = None
        options = ClaudeAgentOptions(
            cwd=str(self.project_dir),
            permission_mode=self.permission_mode,
            can_use_tool=self._can_use_tool,
            mcp_servers={"bridge": self._build_server()},
            hooks={
                "PreToolUse": [
                    HookMatcher(matcher="AskUserQuestion", hooks=[self._redirect_ask_user])
                ]
            },
            system_prompt={
                "type": "preset",
                "preset": "claude_code",
                "append": ASK_SYSTEM_APPEND,
            },
            setting_sources=["user"],
            resume=resume,
        )
        async with ClaudeSDKClient(options=options) as client:
            await client.query(prompt)
            async for message in client.receive_response():
                await self._handle_message(message)
        return self.session_id

    # --------------------------------------------------------------- HITL

    async def _can_use_tool(
        self, tool_name: str, input_data: dict[str, Any], context: Any
    ) -> PermissionResultAllow | PermissionResultDeny:
        if tool_name == "mcp__bridge__ask_user":
            return PermissionResultAllow(updated_input=input_data)
        if tool_name == "ExitPlanMode":
            return await self._ask_plan(input_data)
        summary, _ = summarize_tool_input(tool_name, input_data)
        return await self._ask_permission(tool_name, summary, input_data)

    async def _ask_permission(
        self, tool_name: str, summary: str, input_data: dict[str, Any]
    ) -> PermissionResultAllow | PermissionResultDeny:
        pending = self.broker.create(
            "permission",
            self.session_id or "unknown",
            self.chat_id,
            {"tool": tool_name, "summary": summary, "project": self.project_name},
            self.config.ask_timeout_s,
        )
        sent = await self._send_pending_card(
            pending,
            permission_card(self.project_name, pending.id, tool_name, summary),
        )
        if not sent:
            return PermissionResultDeny(
                message="bridge 无法发送飞书卡片，请在本地处理这次权限请求。",
                interrupt=False,
            )
        try:
            answer = await self.broker.wait(pending, self.config.ask_timeout_s)
        except asyncio.TimeoutError:
            await self._update_pending_card(
                pending, done_card(self.project_name, "权限", "已过期", "用户未在时限内响应。")
            )
            return PermissionResultDeny(
                message="用户在时限内没有响应，已拒绝这次调用。", interrupt=False
            )

        self.store.finish(pending.id, "done")
        if answer == "allow":
            return PermissionResultAllow(updated_input=input_data)
        return PermissionResultDeny(message="用户拒绝了这个操作。", interrupt=False)

    async def _ask_plan(
        self, input_data: dict[str, Any]
    ) -> PermissionResultAllow | PermissionResultDeny:
        plan_text = str(input_data.get("plan") or "")
        pending = self.broker.create(
            "plan",
            self.session_id or "unknown",
            self.chat_id,
            {"plan": plan_text[:3000], "project": self.project_name},
            self.config.ask_timeout_s,
        )
        sent = await self._send_pending_card(
            pending, plan_card(self.project_name, pending.id, plan_text)
        )
        if not sent:
            return PermissionResultDeny(
                message="bridge 无法发送飞书卡片，请在本地审阅计划。", interrupt=False
            )
        try:
            answer = await self.broker.wait(pending, self.config.ask_timeout_s)
        except asyncio.TimeoutError:
            await self._update_pending_card(
                pending, done_card(self.project_name, "计划", "已过期", "用户未在时限内响应。")
            )
            return PermissionResultDeny(
                message="用户在时限内没有审阅计划，已拒绝。", interrupt=False
            )

        self.store.finish(pending.id, "done")
        if answer == "approve":
            return PermissionResultAllow(updated_input=input_data)
        return PermissionResultDeny(
            message="用户拒绝了这个计划。请修改计划后再次提交审阅。", interrupt=False
        )

    # ------------------------------------------------------------- ask_user

    def _build_server(self):
        host = self

        @tool(
            "ask_user",
            (
                "Ask the human a question and return their selected answer. "
                "For multiple questions pass `questions`; set each question's "
                "`multi_select` and `allow_free_text` flags to match the user's "
                "needs. `allow_free_text` adds an input so the user can type a "
                "custom answer."
            ),
            {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "options": {"type": "array", "items": {"type": "string"}},
                    "multi_select": {"type": "boolean"},
                    "allow_free_text": {"type": "boolean"},
                    "questions": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "question": {"type": "string"},
                                "options": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                },
                                "multi_select": {
                                    "type": "boolean",
                                    "description": "Allow selecting multiple options.",
                                },
                                "allow_free_text": {
                                    "type": "boolean",
                                    "description": (
                                        "Show a text input for a custom answer. Set true "
                                        "whenever the user may type/补充, or when the "
                                        "options are not exhaustive. Text and options "
                                        "are mutually exclusive; text wins."
                                    ),
                                },
                            },
                            "required": ["question", "options"],
                        },
                    },
                },
            },
        )
        async def ask_user(args: dict[str, Any]) -> dict[str, Any]:
            question = str(args.get("question") or "")
            options = [str(item) for item in (args.get("options") or [])]
            questions = args.get("questions") or []
            return await host._ask_user(
                question,
                options,
                multi_select=bool(args.get("multi_select")),
                allow_free_text=bool(args.get("allow_free_text")),
                questions=questions,
            )

        return create_sdk_mcp_server("bridge", "1.0.0", [ask_user])

    async def _ask_user(
        self,
        question: str,
        options: list[str],
        multi_select: bool = False,
        allow_free_text: bool = False,
        questions: list[dict[str, Any]] | None = None,
        context: str = "",
        descriptions: list[str] | None = None,
    ) -> dict[str, Any]:
        descriptions = list(descriptions or [])
        if questions:
            return await self._ask_multi_question(questions, context)
        if multi_select and options:
            if allow_free_text:
                return await self._ask_multi_text(
                    question, options, context, descriptions
                )
            return await self._ask_multi(question, options, context, descriptions)
        if allow_free_text:
            if options:
                return await self._ask_single_text(
                    question, options, context, descriptions
                )
            return await self._ask_text(question, context)
        if not options:
            return _tool_text("（没有提供选项，请回到本地回答）")
        pending = self.broker.create(
            "question",
            self.session_id or "unknown",
            self.chat_id,
            {
                "question": question,
                "options": options,
                "context": context,
                "descriptions": descriptions,
                "project": self.project_name,
            },
            self.config.ask_timeout_s,
        )
        sent = await self._send_pending_card(
            pending,
            question_card(
                self.project_name,
                pending.id,
                question,
                options,
                context,
                descriptions,
            ),
        )
        if not sent:
            return _tool_text("（bridge 无法发送飞书卡片，请回到本地回答）")
        try:
            answer = await self.broker.wait(pending, self.config.ask_timeout_s)
        except asyncio.TimeoutError:
            await self._update_pending_card(
                pending, done_card(self.project_name, "问题", "已过期", "用户未在时限内回答。")
            )
            return _tool_text("（用户未在时限内回答）")

        self.store.finish(pending.id, "done")
        if answer == "cancel":
            return _tool_text("用户取消了回答。")
        if isinstance(answer, str) and answer.startswith("option:"):
            try:
                index = int(answer.split(":", 1)[1])
                selected = options[index]
            except (ValueError, IndexError):
                selected = str(answer)
        else:
            selected = str(answer)
        return _tool_text(selected)

    async def _ask_multi(
        self,
        question: str,
        options: list[str],
        context: str = "",
        descriptions: list[str] | None = None,
    ) -> dict[str, Any]:
        pending = self.broker.create(
            "multi",
            self.session_id or "unknown",
            self.chat_id,
            {
                "question": question,
                "options": options,
                "selected": [],
                "context": context,
                "descriptions": list(descriptions or []),
                "project": self.project_name,
            },
            self.config.ask_timeout_s,
        )
        sent = await self._send_pending_card(
            pending,
            multi_card(
                self.project_name,
                pending.id,
                question,
                options,
                [],
                context=context,
                descriptions=descriptions,
            ),
        )
        if not sent:
            return _tool_text("（bridge 无法发送飞书卡片，请回到本地回答）")
        try:
            answer = await self.broker.wait(pending, self.config.ask_timeout_s)
        except asyncio.TimeoutError:
            await self._update_pending_card(
                pending, done_card(self.project_name, "多选", "已过期", "用户未在时限内回答。")
            )
            return _tool_text("（用户未在时限内回答）")

        self.store.finish(pending.id, "done")
        if answer == "cancel":
            return _tool_text("用户取消了回答。")
        if isinstance(answer, str) and answer.startswith("multi:"):
            raw = answer.split(":", 1)[1]
            indices = [int(item) for item in raw.split(",") if item.strip().isdigit()]
            selected = [options[index] for index in indices if 0 <= index < len(options)]
            return _tool_text("\n".join(selected) if selected else "（未选择任何选项）")
        return _tool_text(str(answer))

    async def _ask_multi_question(
        self, questions: list[dict[str, Any]], context: str = ""
    ) -> dict[str, Any]:
        try:
            normalized = normalize_multi_questions(questions)
        except ValueError as exc:
            return _tool_text(f"（{exc}）")

        pending = self.broker.create(
            "multi_question",
            self.session_id or "unknown",
            self.chat_id,
            {"questions": normalized, "context": context, "project": self.project_name},
            self.config.ask_timeout_s,
        )
        sent = await self._send_pending_card(
            pending,
            multi_question_card(
                self.project_name, pending.id, normalized, context=context
            ),
        )
        if not sent:
            return _tool_text("（bridge 无法发送飞书卡片，请回到本地回答）")
        try:
            answer = await self.broker.wait(pending, self.config.ask_timeout_s)
        except asyncio.TimeoutError:
            await self._update_pending_card(
                pending, done_card(self.project_name, "多问题", "已过期", "用户未在时限内回答。")
            )
            return _tool_text("（用户未在时限内回答）")

        self.store.finish(pending.id, "done")
        if answer == "cancel":
            return _tool_text("用户取消了回答。")
        if isinstance(answer, str) and answer.startswith("multi_question:"):
            try:
                data = json.loads(answer.split(":", 1)[1])
            except (ValueError, TypeError):
                data = {}
            answers = data.get("answers") or []
            lines = []
            for index, item in enumerate(normalized, 1):
                raw = answers[index - 1] if index - 1 < len(answers) else {}
                selected = raw.get("selected") if isinstance(raw, dict) else None
                if isinstance(selected, int):
                    selected = [selected]
                indices = [
                    value
                    for value in (selected or [])
                    if isinstance(value, int) and 0 <= value < len(item["options"])
                ]
                texts = [item["options"][value] for value in indices]
                text = str(raw.get("text") or "") if isinstance(raw, dict) else ""
                if text:
                    lines.append(f"Q{index}: {text}")
                elif texts:
                    lines.append(f"Q{index}: {', '.join(texts)}")
                else:
                    lines.append(f"Q{index}: （未回答）")
            return _tool_text("\n".join(lines))
        return _tool_text(str(answer))

    async def _ask_single_text(
        self,
        question: str,
        options: list[str],
        context: str = "",
        descriptions: list[str] | None = None,
    ) -> dict[str, Any]:
        pending = self.broker.create(
            "single_text",
            self.session_id or "unknown",
            self.chat_id,
            {
                "question": question,
                "options": options,
                "selected": None,
                "context": context,
                "descriptions": list(descriptions or []),
                "project": self.project_name,
            },
            self.config.ask_timeout_s,
        )
        sent = await self._send_pending_card(
            pending,
            single_text_card(
                self.project_name,
                pending.id,
                question,
                options,
                selected=None,
                context=context,
                descriptions=descriptions,
            ),
        )
        if not sent:
            return _tool_text("（bridge 无法发送飞书卡片，请回到本地回答）")
        try:
            answer = await self.broker.wait(pending, self.config.ask_timeout_s)
        except asyncio.TimeoutError:
            await self._update_pending_card(
                pending, done_card(self.project_name, "问题", "已过期", "用户未在时限内回答。")
            )
            return _tool_text("（用户未在时限内回答）")

        self.store.finish(pending.id, "done")
        if answer == "cancel":
            return _tool_text("用户取消了回答。")
        if isinstance(answer, str) and answer.startswith("single_text:"):
            try:
                data = json.loads(answer.split(":", 1)[1])
            except (ValueError, TypeError):
                data = {}
            selected = data.get("selected")
            text = str(data.get("text") or "")
            parts = []
            if isinstance(selected, int) and 0 <= selected < len(options):
                parts.append("选项: " + options[selected])
            if text:
                parts.append("补充: " + text)
            return _tool_text("\n".join(parts) or "（未选择/未输入）")
        return _tool_text(str(answer))

    async def _ask_multi_text(
        self,
        question: str,
        options: list[str],
        context: str = "",
        descriptions: list[str] | None = None,
    ) -> dict[str, Any]:
        pending = self.broker.create(
            "multi_text",
            self.session_id or "unknown",
            self.chat_id,
            {
                "question": question,
                "options": options,
                "selected": [],
                "context": context,
                "descriptions": list(descriptions or []),
                "project": self.project_name,
            },
            self.config.ask_timeout_s,
        )
        sent = await self._send_pending_card(
            pending,
            multi_text_card(
                self.project_name,
                pending.id,
                question,
                options,
                [],
                context=context,
                descriptions=descriptions,
            ),
        )
        if not sent:
            return _tool_text("（bridge 无法发送飞书卡片，请回到本地回答）")
        try:
            answer = await self.broker.wait(pending, self.config.ask_timeout_s)
        except asyncio.TimeoutError:
            await self._update_pending_card(
                pending, done_card(self.project_name, "多选", "已过期", "用户未在时限内回答。")
            )
            return _tool_text("（用户未在时限内回答）")

        self.store.finish(pending.id, "done")
        if answer == "cancel":
            return _tool_text("用户取消了回答。")
        if isinstance(answer, str) and answer.startswith("multi_text:"):
            try:
                data = json.loads(answer.split(":", 1)[1])
            except (ValueError, TypeError):
                data = {}
            selected = [
                options[index]
                for index in (data.get("selected") or [])
                if isinstance(index, int) and 0 <= index < len(options)
            ]
            text = str(data.get("text") or "")
            parts = []
            if selected:
                parts.append("选项: " + ", ".join(selected))
            if text:
                parts.append("补充: " + text)
            return _tool_text("\n".join(parts) or "（未选择/未输入）")
        return _tool_text(str(answer))

    async def _ask_text(self, question: str, context: str = "") -> dict[str, Any]:
        pending = self.broker.create(
            "text",
            self.session_id or "unknown",
            self.chat_id,
            {"question": question, "context": context, "project": self.project_name},
            self.config.ask_timeout_s,
        )
        sent = await self._send_pending_card(
            pending,
            text_card(self.project_name, pending.id, question, context=context),
        )
        if not sent:
            return _tool_text("（bridge 无法发送飞书卡片，请回到本地回答）")
        try:
            answer = await self.broker.wait(pending, self.config.ask_timeout_s)
        except asyncio.TimeoutError:
            await self._update_pending_card(
                pending, done_card(self.project_name, "输入", "已过期", "用户未在时限内回答。")
            )
            return _tool_text("（用户未在时限内回答）")

        self.store.finish(pending.id, "done")
        if answer == "cancel":
            return _tool_text("用户取消了回答。")
        if isinstance(answer, str) and answer.startswith("text:"):
            return _tool_text(answer.split(":", 1)[1])
        return _tool_text(str(answer))

    def _redirect_ask_user(self, input_data, tool_use_id, context):
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": (
                    "AskUserQuestion is unavailable in this headless session. "
                    "Call mcp__bridge__ask_user with the same question and options."
                ),
                "additionalContext": (
                    "Use mcp__bridge__ask_user(question, options) for every question."
                ),
            }
        }

    # ------------------------------------------------------------- messages

    async def _handle_message(self, message: Any) -> None:
        if isinstance(message, SystemMessage):
            if message.subtype == "init":
                session_id = (message.data or {}).get("session_id")
                if session_id:
                    self.session_id = str(session_id)
                if self.session_id and self.on_session_id is not None:
                    self.on_session_id(self.session_id)
                self._log("init", {"model": (message.data or {}).get("model")})
                await self._progress_start()
            return

        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock) and block.text.strip():
                    self._turn_text.append(block.text)
                    print(f"[assistant] {block.text[:200]}", flush=True)
                elif isinstance(block, ThinkingBlock):
                    continue
                elif isinstance(block, ToolUseBlock):
                    print(f"[tool] {block.name}", flush=True)
                    self._log("tool_use", {"tool": block.name})
                    await self._progress_milestone(block.name, block.input)
            if message.session_id:
                self.session_id = message.session_id
            return

        if isinstance(message, ResultMessage):
            if message.session_id:
                self.session_id = message.session_id
            detail = (message.result or "").strip()
            if not detail:
                detail = f"stop_reason={message.stop_reason}"
            template = "red" if message.is_error else "green"
            finished = await self._progress_finish(message.is_error, detail)
            if not finished:
                card = status_card(
                    self.project_name,
                    "出错" if message.is_error else "完成",
                    detail,
                    template,
                )
                try:
                    await asyncio.to_thread(
                        self.transport.send_card, self.chat_id, card
                    )
                except Exception as exc:
                    # A Feishu outage must not fail the Claude turn.
                    print(f"[bridge] status card send failed: {exc}", flush=True)
            self._log(
                "result",
                {
                    "is_error": message.is_error,
                    "stop_reason": message.stop_reason,
                    "cost_usd": message.total_cost_usd,
                    "summary": redact_text(detail, 300)[0],
                },
            )
            self._turn_text.clear()

    # --------------------------------------------------------------- helpers

    async def _progress_start(self) -> None:
        if self.reporter is None:
            return
        try:
            await asyncio.to_thread(self.reporter.start)
        except Exception as exc:
            print(f"[bridge] progress start failed: {exc}", flush=True)

    async def _progress_milestone(self, tool: str, input_data: Any) -> None:
        if self.reporter is None:
            return
        try:
            await asyncio.to_thread(
                self.reporter.milestone, tool, input_data if isinstance(input_data, dict) else {}
            )
        except Exception as exc:
            print(f"[bridge] progress milestone failed: {exc}", flush=True)

    async def _progress_finish(self, is_error: bool, detail: str) -> bool:
        if self.reporter is None:
            return False
        try:
            return await asyncio.to_thread(self.reporter.finish, is_error, detail)
        except Exception as exc:
            print(f"[bridge] progress finish failed: {exc}", flush=True)
            return False

    async def _send_pending_card(self, pending: Pending, card: dict[str, Any]) -> bool:
        try:
            message_id = await asyncio.to_thread(
                self.transport.send_card, self.chat_id, card
            )
        except Exception as exc:
            print(f"[bridge] send card failed: {exc}", flush=True)
            self.store.finish(pending.id, "failed")
            self._log("send_failed", {"kind": pending.kind, "error": str(exc)[:200]})
            return False
        self.store.set_message(pending.id, message_id)
        self._log("card_sent", {"kind": pending.kind, "message_id": message_id})
        return True

    async def _update_pending_card(self, pending: Pending, card: dict[str, Any]) -> None:
        current = self.store.get(pending.id)
        message_id = current.message_id if current else pending.message_id
        if not message_id:
            return
        try:
            await asyncio.to_thread(self.transport.update_card, message_id, card)
        except Exception as exc:
            print(f"[bridge] update card failed: {exc}", flush=True)

    def _log(self, event_type: str, fields: dict[str, Any]) -> None:
        record = {
            "ts": time.time(),
            "type": event_type,
            "project": str(self.project_dir),
            "session_id": self.session_id,
            **fields,
        }
        path = self.config.state_dir / "events.jsonl"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            pass


def _tool_text(text: str) -> dict[str, Any]:
    # This goes back to the model, not to Feishu. Redaction here would
    # corrupt the user's answer (e.g. "token=abc" -> "token=[已脱敏]").
    return {"content": [{"type": "text", "text": text}]}
