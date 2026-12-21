"""Handle Feishu `im.message.receive_v1` events for Phase A group commands.

Runs on a worker thread spawned by FeishuTransport, so blocking work (session
submit, REST replies) never stalls the long-connection callback.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from . import peer_session
from .commands import HELP_TEXT, MAX_TASK_CHARS, parse_command
from .config import PROGRESS_MODES, PROGRESS_STYLES, Config
from .feishu import FeishuTransport
from .help import (
    binding_done_card,
    help_card,
    no_permission_card,
    setup_card,
    welcome_text,
)
from .router import say_target_card, takeover_card
from .idempotency import EventDeduper

if TYPE_CHECKING:
    from .session_manager import SessionManager

MessagePayload = dict[str, Any]


def _message_text(payload: MessagePayload) -> str:
    raw = payload.get("content") or ""
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return str(raw)
    if isinstance(data, dict):
        return str(data.get("text") or "")
    return str(data)


def _looks_like_path(text: str) -> bool:
    value = str(text or "").strip().strip('"').strip("'")
    if not value:
        return False
    if value.startswith("~"):
        return True
    if re.match(r"^[A-Za-z]:[\\/]", value):
        return True
    if value.startswith("\\\\") or value.startswith("//"):
        return True
    return value.startswith("/") and len(value) > 1


def _has_bot_mention(payload: MessagePayload) -> bool:
    for mention in payload.get("mentions") or []:
        if isinstance(mention, dict) and mention.get("mentioned_type") == "bot":
            return True
    return False


def make_message_handler(
    config: Config,
    manager: "SessionManager",
    transport: FeishuTransport,
    deduper: EventDeduper,
    progress: Any = None,
    onboarding: Any = None,
    setup: Any = None,
    local_active: Callable[[str], bool] | None = None,
    peer_deliver: Callable[[str, str], str] | None = None,
    broker: Any = None,
) -> Callable[[MessagePayload], None]:
    def reply(chat_id: str, text: str) -> None:
        try:
            transport.send_text(chat_id, text)
        except Exception as exc:  # never let a reply failure kill the worker
            print(f"[bridge] message reply failed: {exc}", flush=True)

    def send_help(
        chat_id: str, project_name: str, topic: str | None = None, intro: str = ""
    ) -> None:
        try:
            transport.send_card(
                chat_id, help_card(project_name, topic=topic, intro=intro)
            )
        except Exception as exc:
            print(f"[bridge] help card failed: {exc}", flush=True)
            reply(chat_id, f"项目：{project_name}\n\n{HELP_TEXT}")

    def send_card(chat_id: str, card: dict[str, Any]) -> None:
        try:
            transport.send_card(chat_id, card)
        except Exception as exc:
            print(f"[bridge] card send failed: {exc}", flush=True)

    def send_setup(chat_id: str, error: str = "") -> None:
        if onboarding is not None:
            onboarding.mark_sent(chat_id)
        send_card(chat_id, setup_card(error))

    def bind(chat_id: str, path: str, *, rebind: bool) -> str | None:
        try:
            project = config.bind_project(
                chat_id,
                path,
                rebind=rebind,
                is_chat_alive=transport.chat_exists,
            )
        except Exception as exc:
            send_setup(chat_id, str(exc))
            return None
        from .hooks_install import status as hooks_status

        try:
            hook_state = hooks_status(project)
        except Exception:
            hook_state = {}
        offer_remote = not (
            hook_state.get("hooks") == "true" and hook_state.get("mcp") == "true"
        )
        send_card(
            chat_id,
            binding_done_card(
                Path(project).name, project, chat_id, offer_remote=offer_remote
            ),
        )
        if setup is not None and setup.note_binding(chat_id, project):
            print(
                f"[bridge] setup complete chat={chat_id} project={project}",
                flush=True,
            )
        return project

    def handle(payload: MessagePayload) -> None:
        chat_id = str(payload.get("chat_id") or "")
        message_id = str(payload.get("message_id") or "")
        event_id = str(payload.get("event_id") or "")

        # Only group text messages from humans that actually mention the bot.
        if payload.get("sender_type") != "user":
            return
        if payload.get("message_type") != "text":
            return
        if payload.get("chat_type") != "group":
            return
        if not _has_bot_mention(payload):
            return
        if not deduper.check_and_add(message_id or event_id):
            return

        sender = str(payload.get("sender_open_id") or "")
        if sender not in config.allowed_open_ids:
            if setup is not None and setup.claim_operator(sender):
                config.add_operator(sender)
                reply(chat_id, f"已将你的 open_id {sender} 加入白名单。")
            else:
                print(f"[bridge] rejected operator open_id={sender}", flush=True)
                reply(
                    chat_id,
                    f"无权限。你的 open_id 是 {sender or '（未知）'}；"
                    "请让管理员把它加入 allowed_open_ids 后重启 serve。",
                )
                return
        elif setup is not None and setup.is_active():
            setup.claim_operator(sender)
        if progress is not None:
            progress.note_interaction()

        text = _message_text(payload)
        command = parse_command(text)
        project = config.project_for_chat(chat_id)

        if not project:
            if command.name in {"bind", "rebind"}:
                target = command.arg.strip()
                if not target:
                    send_setup(chat_id, "请填写项目开发目录的绝对路径。")
                    return
                bind(chat_id, target, rebind=command.name == "rebind")
                return
            if _looks_like_path(command.arg):
                bind(chat_id, command.arg.strip(), rebind=False)
                return
            send_setup(chat_id)
            return

        project_name = Path(project).name

        if command.name == "bind":
            target = command.arg.strip()
            if not target:
                reply(chat_id, "用法：/bind <项目绝对路径>")
                return
            bind(chat_id, target, rebind=False)
            return

        if command.name == "rebind":
            target = command.arg.strip()
            if not target:
                reply(chat_id, "用法：/rebind <项目绝对路径>")
                return
            bind(chat_id, target, rebind=True)
            return

        if command.name == "help":
            topic = command.arg.strip().lower() or None
            send_help(chat_id, project_name, topic=topic)
            return

        if command.name == "run":
            raw_task = command.arg.strip()
            force = raw_task == "--force" or raw_task.startswith("--force ")
            if force:
                raw_task = raw_task[len("--force"):].strip()
            task = raw_task
            if not task:
                send_help(chat_id, project_name, topic="run")
                return
            if len(task) > MAX_TASK_CHARS:
                reply(
                    chat_id,
                    f"任务太长：{len(task)} 字符，上限 {MAX_TASK_CHARS}。",
                )
                return
            if local_active is not None and not force and local_active(project):
                reply(
                    chat_id,
                    "本地会话仍在运行。远程任务会在独立的新会话中执行，"
                    "不会接入当前窗口。\n确认请发送：/run --force <任务>",
                )
                return
            try:
                record = manager.submit(project, task)
            except Exception as exc:
                reply(chat_id, f"提交失败：{exc}")
                return
            short_id = str(record.get("id") or "")[:8]
            display = str(record.get("display_name") or project_name)
            reply(chat_id, f"已提交（新会话，独立于本地窗口）：{display}（{short_id}）")
            return

        if command.name == "say":
            text = command.arg.strip()
            if not text:
                reply(chat_id, "用法：/say <要发给本地会话的文字>")
                return
            if len(text) > MAX_TASK_CHARS:
                reply(
                    chat_id,
                    f"消息太长：{len(text)} 字符，上限 {MAX_TASK_CHARS}。",
                )
                return
            if peer_deliver is not None:
                try:
                    label = peer_deliver(project, text)
                except peer_session.PeerError as exc:
                    reply(chat_id, f"注入失败：{exc}")
                    return
                reply(chat_id, f"已发送到本地会话（{label}），等待它继续执行。")
                return
            try:
                sessions = peer_session.list_sessions(project)
            except peer_session.PeerError as exc:
                reply(chat_id, f"注入失败：{exc}")
                return
            if not sessions:
                reply(chat_id, "注入失败：该项目没有活跃的本地 Claude 会话")
                return
            if len(sessions) == 1 or broker is None:
                session = sessions[0]
                try:
                    label = peer_session.deliver_to(session, text)
                except peer_session.PeerError as exc:
                    reply(chat_id, f"注入失败：{exc}")
                    return
                if peer_session.will_queue(session):
                    status = str(session.get("status") or "").strip().lower()
                    if status == "busy":
                        note = "它正在执行当前任务，消息已排队，等这一轮结束后处理。"
                    else:
                        note = (
                            "它当前不是空闲状态（终端/等待输入），"
                            "消息可能不会立即处理。"
                        )
                    reply(
                        chat_id,
                        f"已发送到本地会话（{label}）。{note}\n"
                        "若你在电脑前、想立即得到答复，可用 Claude Code 的 "
                        "`/btw <问题>` 旁问（不打断当前任务）。",
                    )
                else:
                    reply(chat_id, f"已发送到本地会话（{label}），等待它继续执行。")
                return
            candidates = [
                {
                    "key": peer_session.session_key(session),
                    "label": peer_session.session_label(session),
                    "description": peer_session.session_description(session),
                }
                for session in sessions
            ]
            pending = broker.create(
                "say_target",
                "say",
                chat_id,
                {"text": text, "project": project, "candidates": candidates},
                getattr(config, "ask_timeout_s", 1800.0),
            )
            send_card(
                chat_id,
                say_target_card(project_name, pending.id, candidates, text),
            )
            reply(
                chat_id,
                f"检测到 {len(sessions)} 个本地会话，请在上方卡片选择目标会话。",
            )
            return

        if command.name == "takeover":
            raw = command.arg.strip()
            pid_filter: int | None = None
            task = raw
            if raw.startswith("--pid "):
                parts = raw.split(maxsplit=2)
                try:
                    pid_filter = int(parts[1])
                except (IndexError, ValueError):
                    reply(chat_id, "用法：/takeover --pid <pid> <任务>")
                    return
                task = parts[2].strip() if len(parts) > 2 else ""
            if not task:
                reply(chat_id, "用法：/takeover <任务>（多个会话时 /takeover --pid <pid> <任务>）")
                return
            if len(task) > MAX_TASK_CHARS:
                reply(chat_id, f"任务太长：{len(task)} 字符，上限 {MAX_TASK_CHARS}。")
                return
            try:
                sessions = peer_session.list_sessions(project)
            except peer_session.PeerError as exc:
                reply(chat_id, f"接管失败：{exc}")
                return
            if pid_filter is not None:
                sessions = [
                    item for item in sessions if item.get("pid") == pid_filter
                ]
                if not sessions:
                    reply(chat_id, f"未找到 pid={pid_filter} 的活跃会话")
                    return
            if not sessions:
                reply(chat_id, "接管失败：该项目没有活跃的本地 Claude 会话")
                return
            if len(sessions) > 1:
                labels = "；".join(
                    peer_session.session_label(item) for item in sessions
                )
                reply(
                    chat_id,
                    f"检测到多个会话：{labels}。\n"
                    "请用 /takeover --pid <pid> <任务> 指定要接管的会话。",
                )
                return
            session = sessions[0]
            if peer_session.will_queue(session):
                reply(
                    chat_id,
                    "该会话当前不在空闲状态（执行中/终端），不能接管；"
                    "请等它空闲后再试。",
                )
                return
            if broker is None:
                reply(chat_id, "接管失败：pending broker 不可用")
                return
            label = peer_session.session_label(session)
            pending = broker.create(
                "takeover",
                "takeover",
                chat_id,
                {
                    "task": task,
                    "project": project,
                    "pid": session.get("pid"),
                    "session_id": str(session.get("sessionId") or ""),
                    "label": label,
                },
                getattr(config, "ask_timeout_s", 1800.0),
            )
            send_card(chat_id, takeover_card(project_name, pending.id, label, task))
            reply(
                chat_id,
                "已发送接管确认卡：确认后会关闭本地窗口，"
                "由 bridge 接管同一对话继续执行。",
            )
            return

        if command.name == "continue":
            task = command.arg.strip()
            if not task:
                reply(
                    chat_id,
                    "用法：/continue <任务>（继续当前会话；/sessions 查看，"
                    "/switch <序号> 切换）",
                )
                return
            if len(task) > MAX_TASK_CHARS:
                reply(chat_id, f"任务太长：{len(task)} 字符，上限 {MAX_TASK_CHARS}。")
                return
            record = manager.current(chat_id)
            if record is None:
                reply(
                    chat_id,
                    "没有可继续的当前会话；请先 /run 或 /takeover 开始一个。",
                )
                return
            short = str(record.get("id") or "")[:8]
            if record.get("state") == "running":
                reply(chat_id, "当前会话仍在执行中，不能继续；请等它结束或先 /stop。")
                return
            session_id = str(record.get("session_id") or "")
            project_path = str(record.get("project") or "")
            if not session_id or not project_path:
                reply(chat_id, "当前会话缺少可恢复的上下文，无法继续。")
                return
            try:
                started = manager.submit(project_path, task, resume=session_id)
            except Exception as exc:
                reply(chat_id, f"继续失败：{exc}")
                return
            short_new = str(started.get("id") or "")[:8]
            display = str(started.get("display_name") or project_name)
            reply(
                chat_id,
                f"已继续当前会话（{short}）：{display}（{short_new}）",
            )
            return

        if command.name == "switch":
            arg = command.arg.strip()
            if not arg:
                reply(chat_id, "用法：/switch <序号>（序号来自 /sessions）")
                return
            chat_records = [
                item for item in manager.list() if item.get("chat_id") == chat_id
            ]
            recent = chat_records[-10:]
            record = None
            if arg.isdigit():
                index = int(arg)
                if 1 <= index <= len(recent):
                    record = recent[index - 1]
                else:
                    reply(
                        chat_id,
                        f"序号超出范围（当前 {len(recent)} 个会话）；用 /sessions 查看。",
                    )
                    return
            else:
                matches = [
                    item
                    for item in chat_records
                    if str(item.get("id") or "").startswith(arg)
                ]
                if not matches:
                    reply(chat_id, "没有找到该会话；用 /sessions 查看本群会话。")
                    return
                if len(matches) > 1:
                    reply(chat_id, "短 id 不唯一，请提供更长的前缀或使用序号。")
                    return
                record = matches[0]
            updated = manager.set_current(chat_id, str(record.get("id") or ""))
            if updated is None:
                reply(chat_id, "切换失败：会话不存在。")
                return
            reply(
                chat_id,
                f"已切换当前会话：{str(updated.get('id') or '')[:8]}  "
                f"{updated.get('display_name') or ''}；之后 /continue 作用于它。",
            )
            return

        if command.name == "sessions":
            records = [item for item in manager.list() if item.get("chat_id") == chat_id]
            now = time.time()
            lines: list[str] = []
            if records:
                current = manager.current(chat_id) or {}
                current_id = str(current.get("id") or "")
                lines.append("托管会话（★ 为当前，/continue 默认作用于它）：")
                for index, item in enumerate(records[-10:], 1):
                    elapsed = int(
                        max(0.0, now - float(item.get("started_at") or now))
                    )
                    mark = "★" if str(item.get("id") or "") == current_id else " "
                    lines.append(
                        f"{mark}{index}. {str(item.get('id') or '')[:8]}  "
                        f"{item.get('state')}  {elapsed}s  "
                        f"{item.get('display_name') or ''}"
                    )
            else:
                lines.append("托管会话：暂无（/run 或 /takeover 创建）")
            try:
                local_sessions = peer_session.list_sessions(project)
            except peer_session.PeerError:
                local_sessions = []
            lines.append("")
            if local_sessions:
                lines.append("本地会话（/say、/takeover 作用于它）：")
                for item in local_sessions:
                    lines.append(
                        f"- {peer_session.session_label(item)}  "
                        f"{peer_session.session_description(item)}"
                    )
            else:
                lines.append("本地会话：无活跃进程")
            reply(chat_id, "\n".join(lines))
            return

        if command.name == "progress":
            if progress is None:
                reply(chat_id, "进度控制不可用。")
                return
            parts = command.arg.split()
            if not parts:
                reply(chat_id, progress.status_text())
                return
            action = parts[0].lower()
            if action in PROGRESS_MODES and len(parts) == 1:
                progress.set_mode(action)
                reply(chat_id, f"进度模式已设为 {action}（已记忆）。")
                return
            if (
                action == "style"
                and len(parts) == 2
                and parts[1].lower() in PROGRESS_STYLES
            ):
                style = parts[1].lower()
                progress.set_style(style)
                reply(chat_id, f"进度风格已设为 {style}（已记忆）。")
                return
            if action == "reset" and len(parts) == 1:
                progress.reset()
                reply(
                    chat_id,
                    f"已恢复 config 默认：{progress.mode} / {progress.style}。",
                )
                return
            send_help(
                chat_id,
                project_name,
                topic="progress",
                intro="参数不正确，用法如下：",
            )
            return

        if command.name == "stop":
            target = command.arg.strip()
            if not target:
                current = manager.current(chat_id)
                if current is not None and current.get("state") == "running":
                    target = str(current.get("id") or "")
            if not target:
                running = [
                    item
                    for item in manager.list()
                    if item.get("chat_id") == chat_id
                    and item.get("state") == "running"
                ]
                if running:
                    lines = ["用法：/stop（停止当前会话）或 /stop <序号/短 id>", "", "运行中的会话："]
                    lines.extend(
                        f"{str(item.get('id') or '')[:8]}  "
                        f"{item.get('display_name') or ''}"
                        for item in running
                    )
                    reply(chat_id, "\n".join(lines))
                else:
                    reply(chat_id, "当前没有运行中的会话。")
                return
            try:
                record = manager.stop(target)
            except Exception as exc:
                reply(chat_id, f"停止失败：{exc}")
                return
            short_id = str(record.get("id") or "")[:8]
            display = str(record.get("display_name") or "会话")
            if record.get("state") == "stopped":
                reply(chat_id, f"已停止：{display}（{short_id}）")
            else:
                reply(
                    chat_id,
                    f"会话当前状态：{record.get('state')}（{display} / {short_id}）",
                )
            return

        send_help(
            chat_id,
            project_name,
            intro="没有识别这个命令，下面是可用命令。",
        )

    def safe_handle(payload: MessagePayload) -> None:
        try:
            handle(payload)
        except Exception as exc:  # the transport also guards, this adds context
            print(f"[bridge] message handler failed: {exc}", flush=True)

    return safe_handle


def make_bot_added_handler(
    config: Config,
    transport: FeishuTransport,
    onboarding: Any = None,
    setup: Any = None,
) -> Callable[[dict[str, Any]], None]:
    """Send the setup card (or welcome + help) when the bot is added."""

    def handle(payload: dict[str, Any]) -> None:
        chat_id = str(payload.get("chat_id") or "")
        if not chat_id:
            return
        operator = str(payload.get("operator_open_id") or "")
        if operator and operator not in config.allowed_open_ids:
            if setup is not None and setup.claim_operator(operator):
                config.add_operator(operator)
            else:
                try:
                    transport.send_card(chat_id, no_permission_card(operator))
                except Exception as exc:
                    print(f"[bridge] permission card failed: {exc}", flush=True)
                return
        elif operator and setup is not None and setup.is_active():
            setup.claim_operator(operator)
        project = config.project_for_chat(chat_id)
        if not project:
            if onboarding is not None:
                onboarding.mark_sent(chat_id)
            try:
                transport.send_card(chat_id, setup_card())
            except Exception as exc:
                print(f"[bridge] setup card failed: {exc}", flush=True)
            return
        project_name = Path(project).name
        try:
            transport.send_text(chat_id, welcome_text(project_name))
        except Exception as exc:
            print(f"[bridge] welcome text failed: {exc}", flush=True)
        try:
            transport.send_card(chat_id, help_card(project_name))
        except Exception as exc:
            print(f"[bridge] help card failed: {exc}", flush=True)

    return handle
