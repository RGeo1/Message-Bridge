"""CLI entry point: run one Claude turn under the Feishu bridge."""

from __future__ import annotations

import argparse
import asyncio
import atexit
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .claude_host import ClaudeHost
from .config import Config, default_state_dir, load_config
from . import gstack, peer_session
from .control import ControlServer, request as control_request
from .doctor import collect_checks
from .feishu import FeishuTransport
from .help import binding_done_card, setup_card
from .hooks_install import apply_mode as apply_hook_mode
from .hooks_install import install as install_hooks
from .hooks_install import list_projects as list_hook_projects
from .hooks_install import status as hooks_status
from .hooks_install import uninstall as uninstall_hooks
from .hooks_service import HookService
from .mode import load_mode, save_mode
from .idempotency import EventDeduper
from .message_handler import make_bot_added_handler, make_message_handler
from .onboarding import OnboardingScanner, OnboardingState
from .progress import ProgressController
from .serve_utils import ensure_serve, serve_healthy
from .serve_status import (
    pid_alive,
    previous_exit_note,
    write_running,
    write_stopped,
)
from .setup import SetupState
from .redact import redact_text
from .router import (
    done_card,
    multi_card,
    multi_question_card,
    multi_text_card,
    single_text_card,
    text_card,
)
from .session_manager import SessionManager
from .sessions import PendingBroker, PendingStore
from .view import format_event, format_sessions, read_recent_events


def _create_lock_exclusive(lock_path: Path) -> bool:
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(str(os.getpid()))
    return True


def acquire_single_instance_lock(state_dir: Path) -> Path:
    state_dir.mkdir(parents=True, exist_ok=True)
    lock_path = state_dir / "bridge.lock"
    for _attempt in (1, 2):
        if _create_lock_exclusive(lock_path):
            atexit.register(lambda: lock_path.unlink(missing_ok=True))
            return lock_path
        try:
            existing = int(lock_path.read_text(encoding="utf-8").strip() or "0")
        except (OSError, ValueError):
            existing = 0
        if pid_alive(existing):
            raise SystemExit(
                f"另一个 bridge 正在运行 (pid={existing})；如需强制启动，先删除 {lock_path}"
            )
        # Stale lock from a dead process: remove and retry once.
        try:
            lock_path.unlink()
        except FileNotFoundError:
            pass
    raise SystemExit(f"无法获取单实例锁: {lock_path}")


KIND_LABELS = {"permission": "权限", "question": "问题", "plan": "计划"}
OUTCOMES = {
    "allow": "已允许",
    "deny": "已拒绝",
    "approve": "已批准",
    "reject": "已拒绝",
    "cancel": "已取消",
}


def _outcome_for(pending, choice: str) -> str:
    answer = str(pending.answer) if pending.answer is not None else choice
    if answer.startswith(
        (
            "option:",
            "multi:",
            "multi_question:",
            "multi_text:",
            "single_text:",
            "text:",
        )
    ):
        return "已回答"
    return OUTCOMES.get(answer, "已回答" if pending.kind == "question" else "已处理")


def _selected_texts(pending, indices: list[int]) -> str:
    options = pending.payload.get("options") or []
    texts = []
    for index in indices:
        if 0 <= index < len(options):
            texts.append(str(options[index]))
    return "、".join(texts)


def _done_card_for(pending):
    kind_label = KIND_LABELS.get(pending.kind, "操作")
    project = str(pending.payload.get("project") or "项目")
    if pending.status == "expired":
        return done_card(project, kind_label, "已过期")

    answer = str(pending.answer or "")
    detail = ""
    if answer.startswith("option:"):
        options = pending.payload.get("options") or []
        try:
            detail = str(options[int(answer.split(":", 1)[1])])
        except (ValueError, IndexError):
            detail = ""
    elif answer.startswith("multi:"):
        raw = answer.split(":", 1)[1]
        indices = [int(item) for item in raw.split(",") if item.strip().isdigit()]
        detail = _selected_texts(pending, indices)
    elif answer.startswith("multi_text:"):
        try:
            data = json.loads(answer.split(":", 1)[1])
        except (ValueError, TypeError):
            data = {}
        selected = [
            int(item)
            for item in (data.get("selected") or [])
            if str(item).isdigit()
        ]
        texts = _selected_texts(pending, selected)
        text = str(data.get("text") or "")
        parts = []
        if texts:
            parts.append(f"选项: {texts}")
        if text:
            parts.append(f"补充: {text}")
        detail = "；".join(parts)
    elif answer.startswith("multi_question:"):
        try:
            data = json.loads(answer.split(":", 1)[1])
        except (ValueError, TypeError):
            data = {}
        questions = pending.payload.get("questions") or []
        answers = data.get("answers") or []
        parts = []
        for index, question in enumerate(questions, 1):
            raw = answers[index - 1] if index - 1 < len(answers) else {}
            selected = raw.get("selected") if isinstance(raw, dict) else None
            if isinstance(selected, int):
                selected = [selected]
            options = question.get("options") or []
            texts = [
                str(options[value])
                for value in (selected or [])
                if isinstance(value, int) and 0 <= value < len(options)
            ]
            text = str(raw.get("text") or "") if isinstance(raw, dict) else ""
            if text:
                parts.append(f"Q{index}: {text}")
            elif texts:
                parts.append(f"Q{index}: {', '.join(texts)}")
            else:
                parts.append(f"Q{index}: （未回答）")
        detail = "；".join(parts)
    elif answer.startswith("single_text:"):
        try:
            data = json.loads(answer.split(":", 1)[1])
        except (ValueError, TypeError):
            data = {}
        options = pending.payload.get("options") or []
        selected = data.get("selected")
        text = str(data.get("text") or "")
        parts = []
        if isinstance(selected, int) and 0 <= selected < len(options):
            parts.append(f"选项: {options[selected]}")
        if text:
            parts.append(f"补充: {text}")
        detail = "；".join(parts)
    elif answer.startswith("text:"):
        detail = answer.split(":", 1)[1]
    outcome = _outcome_for(pending, answer)
    return done_card(project, kind_label, outcome, detail)


def _has_free_text(pending) -> bool:
    if pending.kind in {"single_text", "multi_text"}:
        return True
    if pending.kind == "multi_question":
        return any(
            bool(question.get("allow_free_text"))
            for question in (pending.payload.get("questions") or [])
        )
    return False


def _choice_indices(raw, options_len: int) -> list[int]:
    """Parse form select values (string / list of strings) into option indices."""
    if raw is None:
        return []
    values = raw if isinstance(raw, list) else [raw]
    indices: list[int] = []
    for value in values:
        try:
            index = int(value)
        except (TypeError, ValueError):
            continue
        if 0 <= index < options_len:
            indices.append(index)
    return indices


def _card_for(pending):
    """Render the current state of a pending item (open or resolved)."""
    project = str(pending.payload.get("project") or "项目")
    context = str(pending.payload.get("context") or "")
    descriptions = list(pending.payload.get("descriptions") or [])
    if pending.status == "open" and pending.kind == "multi":
        return multi_card(
            project,
            pending.id,
            str(pending.payload.get("question") or ""),
            list(pending.payload.get("options") or []),
            list(pending.payload.get("selected") or []),
            context=context,
            descriptions=descriptions,
        )
    if pending.status == "open" and pending.kind == "multi_text":
        return multi_text_card(
            project,
            pending.id,
            str(pending.payload.get("question") or ""),
            list(pending.payload.get("options") or []),
            list(pending.payload.get("selected") or []),
            context=context,
            descriptions=descriptions,
        )
    if pending.status == "open" and pending.kind == "multi_question":
        return multi_question_card(
            project,
            pending.id,
            list(pending.payload.get("questions") or []),
            context=context,
        )
    if pending.status == "open" and pending.kind == "single_text":
        return single_text_card(
            project,
            pending.id,
            str(pending.payload.get("question") or ""),
            list(pending.payload.get("options") or []),
            selected=pending.payload.get("selected"),
            context=context,
            descriptions=descriptions,
        )
    if pending.status == "open" and pending.kind == "text":
        return text_card(
            project,
            pending.id,
            str(pending.payload.get("question") or ""),
            context=context,
        )
    return _done_card_for(pending)


def _form_choice_for(kind: str) -> str:
    if kind == "text":
        return "submit_text"
    if kind in {"single_text", "multi_text", "multi_question"}:
        return "submit"
    return ""


def make_action_handler(
    config: Config,
    broker: PendingBroker,
    store: PendingStore,
    deduper: EventDeduper,
    notify: Callable[[str, str], None] | None = None,
    progress: ProgressController | None = None,
    manager_holder: dict[str, Any] | None = None,
    transport_holder: dict[str, Any] | None = None,
    setup: Any = None,
):
    def handle(
        value: dict[str, Any],
        operator: str,
        event_id: str,
        chat_id: str,
        message_id: str,
        action_payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        action_payload = action_payload or {}

        def send_notice(text: str) -> None:
            if notify is None:
                return
            try:
                notify(chat_id, text)
            except Exception:
                pass
        if operator not in config.allowed_open_ids:
            if setup is not None and setup.claim_operator(operator):
                config.add_operator(operator)
            else:
                return {
                    "ok": False,
                    "toast": {
                        "type": "error",
                        "content": f"操作人不在白名单（open_id: {operator or '未知'}）",
                    },
                }
        elif setup is not None and setup.is_active():
            setup.claim_operator(operator)
        if progress is not None:
            progress.note_interaction()

        action = str(value.get("action") or "")
        if action == "stop_session":
            manager = (manager_holder or {}).get("manager")
            if manager is None:
                return {
                    "ok": False,
                    "toast": {"type": "error", "content": "停止不可用"},
                }
            target = str(value.get("session_id") or "")
            try:
                record = manager.stop(target)
            except Exception as exc:
                return {
                    "ok": False,
                    "toast": {"type": "error", "content": f"停止失败：{exc}"},
                }
            short_id = str(record.get("id") or "")[:8]
            display = str(record.get("display_name") or "会话")
            send_notice(f"已停止：{display}（{short_id}）")
            return {
                "ok": True,
                "toast": {"type": "success", "content": f"已停止 {short_id}"},
            }

        if action == "enable_remote":
            project = str(value.get("project") or "").strip()
            if not project or config.chat_id_for(project) != chat_id:
                return {
                    "ok": False,
                    "toast": {"type": "error", "content": "项目与本群不匹配"},
                }
            if str(value.get("choice") or "") != "yes":
                return {
                    "ok": True,
                    "toast": {
                        "type": "info",
                        "content": "稍后可在项目目录运行 feishu-bridge remote on",
                    },
                }
            try:
                install_hooks(project)
                state = config.state_dir
                save_mode(state, "remote")
                apply_hook_mode(state, "remote")
                gstack.set_destructive_guard(False)
                ensure_serve(load_config(Path(project)))
            except Exception as exc:
                return {
                    "ok": False,
                    "toast": {"type": "error", "content": f"开启失败：{exc}"},
                }
            send_notice(
                "已开启远程模式；请在项目目录重启 Claude 会话（claude --continue）。"
            )
            return {
                "ok": True,
                "toast": {"type": "success", "content": "已开启远程模式"},
            }

        form_value = action_payload.get("form_value") or {}
        if "project_dir" in form_value:
            if event_id and not deduper.check_and_add(event_id):
                return {"ok": True, "toast": {"type": "info", "content": "已处理"}}
            try:
                transport = (transport_holder or {}).get("transport")
                project = config.bind_project(
                    chat_id,
                    str(form_value.get("project_dir") or ""),
                    is_chat_alive=(
                        transport.chat_exists if transport is not None else None
                    ),
                )
            except Exception as exc:
                return {
                    "ok": False,
                    "toast": {"type": "error", "content": "初始化失败"},
                    "update": setup_card(str(exc)),
                }
            if setup is not None and setup.note_binding(chat_id, project):
                print(
                    f"[bridge] setup complete chat={chat_id} project={project}",
                    flush=True,
                )
            try:
                hook_state = hooks_status(project)
            except Exception:
                hook_state = {}
            offer_remote = not (
                hook_state.get("hooks") == "true"
                and hook_state.get("mcp") == "true"
            )
            return {
                "ok": True,
                "toast": {"type": "success", "content": "初始化完成"},
                "update": binding_done_card(
                    Path(project).name,
                    project,
                    chat_id,
                    offer_remote=offer_remote,
                ),
            }

        pending_id = str(value.get("pending_id") or "")
        choice = str(value.get("choice") or "")
        if (not pending_id or not choice) and action_payload.get("form_value"):
            found = store.find_open_by_message(message_id)
            if found is not None:
                pending_id = found.id
                choice = _form_choice_for(found.kind)
        if not pending_id or not choice:
            return {
                "ok": False,
                "toast": {"type": "error", "content": "无效的卡片操作"},
            }

        if event_id and not deduper.check_and_add(event_id):
            existing = store.get(pending_id)
            if existing is not None:
                if existing.status == "open" and _has_free_text(existing):
                    return {"ok": True, "toast": {"type": "info", "content": "已处理"}}
                return {
                    "ok": True,
                    "toast": {"type": "info", "content": "已处理"},
                    "update": _card_for(existing),
                }
            return {"ok": True, "toast": {"type": "info", "content": "已处理"}}

        existing = store.get(pending_id)
        if existing is not None and existing.status == "open":
            if existing.kind == "say_target":
                project_name = str(existing.payload.get("project") or "项目")
                if choice == "cancel":
                    store.finish(existing.id, "done")
                    send_notice("已取消发送")
                    return {
                        "ok": True,
                        "toast": {"type": "info", "content": "已取消"},
                        "update": done_card(
                            Path(project_name).name, "会话", "已取消", "未发送"
                        ),
                    }
                if not choice.startswith("say:"):
                    return {
                        "ok": False,
                        "toast": {"type": "error", "content": "无效的会话选择"},
                    }
                key = choice.split(":", 1)[1]
                text = str(existing.payload.get("text") or "")
                try:
                    sessions = peer_session.list_sessions(project_name)
                    session = next(
                        (
                            item
                            for item in sessions
                            if peer_session.session_key(item) == key
                        ),
                        None,
                    )
                    if session is None:
                        raise peer_session.PeerError("该会话已不在运行")
                    label = peer_session.deliver_to(session, text)
                except peer_session.PeerError as exc:
                    return {
                        "ok": False,
                        "toast": {"type": "error", "content": f"发送失败：{exc}"},
                    }
                busy = peer_session.will_queue(session)
                store.finish(existing.id, "done")
                notice = f"已发送到本地会话（{label}）"
                detail = f"已发送到 {label}"
                if busy:
                    notice += "；会话正在执行，消息已排队（电脑前可用 /btw 旁问）"
                    detail += (
                        "（会话正在执行，消息已排队；电脑前可用 `/btw` 旁问）"
                    )
                send_notice(notice)
                return {
                    "ok": True,
                    "toast": {"type": "success", "content": f"已发送到 {label}"},
                    "update": done_card(
                        Path(project_name).name, "会话", "已回答", detail
                    ),
                }
            if existing.kind == "takeover":
                project_name = str(existing.payload.get("project") or "项目")
                label = str(existing.payload.get("label") or "本地会话")
                if choice == "cancel":
                    store.finish(existing.id, "done")
                    send_notice("已取消接管")
                    return {
                        "ok": True,
                        "toast": {"type": "info", "content": "已取消"},
                        "update": done_card(
                            Path(project_name).name, "会话", "已取消", "未接管"
                        ),
                    }
                if choice != "confirm":
                    return {
                        "ok": False,
                        "toast": {"type": "error", "content": "无效的接管操作"},
                    }
                pid = existing.payload.get("pid")
                session_id = str(existing.payload.get("session_id") or "")
                task = str(existing.payload.get("task") or "")
                manager = (manager_holder or {}).get("manager")
                try:
                    sessions = peer_session.list_sessions(project_name)
                    session = next(
                        (
                            item
                            for item in sessions
                            if item.get("pid") == pid
                        ),
                        None,
                    )
                    if session is None:
                        raise peer_session.PeerError("该会话已不在运行")
                    if peer_session.will_queue(session):
                        raise peer_session.PeerError("会话已不空闲，已取消接管")
                    if not session_id:
                        raise peer_session.PeerError("缺少会话 id，无法恢复")
                    # Validate everything that could fail AFTER the kill first:
                    # never terminate the local session and then discover the
                    # replacement cannot start.
                    if manager is None:
                        raise peer_session.PeerError("会话管理器不可用")
                    if not config.chat_id_for(project_name):
                        raise peer_session.PeerError("项目未绑定飞书群")
                    if not peer_session.terminate(pid):
                        raise peer_session.PeerError("结束本地进程失败")
                    record = manager.submit(
                        project_name, task, resume=session_id
                    )
                except Exception as exc:
                    return {
                        "ok": False,
                        "toast": {"type": "error", "content": f"接管失败：{exc}"},
                    }
                store.finish(existing.id, "done")
                short = str(record.get("id") or "")[:8]
                send_notice(f"已接管本地会话（{label}），新会话 {short} 正在执行")
                return {
                    "ok": True,
                    "toast": {
                        "type": "success",
                        "content": f"已接管，会话 {short}",
                    },
                    "update": done_card(
                        Path(project_name).name,
                        "会话",
                        "已回答",
                        f"已接管 {label}，新会话 {short}",
                    ),
                }
            if existing.kind == "multi_question" and (
                choice.startswith("pick:") or choice.startswith("toggle:")
            ):
                parts = choice.split(":")
                if len(parts) != 3:
                    return {
                        "ok": False,
                        "toast": {"type": "error", "content": "无效的问题选项"},
                        "update": _card_for(existing),
                    }
                try:
                    q_index, o_index = int(parts[1]), int(parts[2])
                except ValueError:
                    q_index, o_index = -1, -1
                updated = store.select_question(pending_id, q_index, o_index)
                if updated is None:
                    response = {
                        "ok": False,
                        "toast": {"type": "error", "content": "选项无效或已过期"},
                    }
                    if not _has_free_text(existing):
                        response["update"] = _card_for(existing)
                    return response
                questions = updated.payload.get("questions") or []
                if any(question.get("allow_free_text") for question in questions):
                    question = questions[q_index]
                    selected = question.get("selected")
                    options = question.get("options") or []
                    if question.get("multi_select"):
                        indices = list(selected or [])
                    else:
                        indices = [selected] if isinstance(selected, int) else []
                    labels = [
                        redact_text(str(options[index]), 80)[0]
                        for index in indices
                        if isinstance(index, int) and 0 <= index < len(options)
                    ]
                    content = (
                        "已选择：" + "、".join(labels) if labels else "已取消选择"
                    )
                    send_notice(f"{content}（输入内容保留，请继续填写后提交）")
                    return {
                        "ok": True,
                        "toast": {"type": "info", "content": content},
                    }
                return {
                    "ok": True,
                    "toast": {"type": "info", "content": "已选择"},
                    "update": _card_for(updated),
                }

            if existing.kind == "multi_question" and choice == "submit":
                questions = list(existing.payload.get("questions") or [])
                form_value = action_payload.get("form_value") or {}
                missing = []
                texts_by_index: dict[int, str] = {}
                selected_by_index: dict[int, list[int]] = {}
                for q_index, question in enumerate(questions):
                    raw_choice = form_value.get(f"choice_{q_index}")
                    if raw_choice is None:
                        selected = question.get("selected")
                        if isinstance(selected, int):
                            selected = [selected]
                        selected = selected or []
                    else:
                        selected = _choice_indices(
                            raw_choice, len(question.get("options") or [])
                        )
                    text = (
                        str(form_value.get(f"answer_{q_index}") or "").strip()
                        if question.get("allow_free_text")
                        else ""
                    )
                    # Options and free text are mutually exclusive; text wins.
                    if text:
                        selected = []
                    texts_by_index[q_index] = text
                    selected_by_index[q_index] = selected
                    if not selected and not text:
                        missing.append(q_index + 1)
                if missing:
                    labels = ", ".join(f"Q{index}" for index in missing)
                    response = {
                        "ok": False,
                        "toast": {
                            "type": "error",
                            "content": f"请回答所有问题：{labels}",
                        },
                    }
                    if not _has_free_text(existing):
                        response["update"] = multi_question_card(
                            str(existing.payload.get("project") or "项目"),
                            pending_id,
                            questions,
                            error=f"请回答所有问题：{labels}",
                            context=str(existing.payload.get("context") or ""),
                        )
                    return response
                answers = []
                for q_index in range(len(questions)):
                    answers.append(
                        {
                            "selected": selected_by_index.get(q_index, []),
                            "text": texts_by_index.get(q_index, ""),
                        }
                    )
                answer = "multi_question:" + json.dumps(
                    {"answers": answers}, ensure_ascii=False
                )
                pending = broker.resolve(pending_id, answer, operator)
                if pending is not None:
                    return {
                        "ok": True,
                        "toast": {"type": "success", "content": "已回答"},
                        "update": _done_card_for(pending),
                    }

            if existing.kind in {"multi", "multi_text"} and choice.startswith("toggle:"):
                try:
                    index = int(choice.split(":", 1)[1])
                except ValueError:
                    index = -1
                toggled = store.toggle(pending_id, index)
                if toggled is None:
                    response = {
                        "ok": False,
                        "toast": {"type": "error", "content": "选项无效或已过期"},
                    }
                    if not _has_free_text(existing):
                        response["update"] = _card_for(existing)
                    return response
                if existing.kind == "multi_text":
                    selected = list(toggled.payload.get("selected") or [])
                    options = toggled.payload.get("options") or []
                    labels = [
                        redact_text(str(options[index]), 80)[0]
                        for index in selected
                        if isinstance(index, int) and 0 <= index < len(options)
                    ]
                    content = (
                        "已选择：" + "、".join(labels) if labels else "已取消选择"
                    )
                    send_notice(f"{content}（输入内容保留，请继续填写后提交）")
                    return {
                        "ok": True,
                        "toast": {"type": "info", "content": content},
                    }
                return {
                    "ok": True,
                    "toast": {"type": "info", "content": "已选择"},
                    "update": _card_for(toggled),
                }

            if existing.kind in {"multi", "multi_text"} and choice == "submit":
                selected = list(existing.payload.get("selected") or [])
                if existing.kind == "multi_text":
                    form_value = action_payload.get("form_value") or {}
                    options = list(existing.payload.get("options") or [])
                    raw_choice = form_value.get("choice_0")
                    if raw_choice is not None:
                        selected = _choice_indices(raw_choice, len(options))
                    text = str(
                        form_value.get("answer_0")
                        or form_value.get("answer")
                        or action_payload.get("input_value")
                        or ""
                    ).strip()
                    if text:
                        selected = []
                    if not selected and not text:
                        return {
                            "ok": False,
                            "toast": {
                                "type": "error",
                                "content": "至少选择一个或输入内容",
                            },
                            "update": multi_text_card(
                                str(existing.payload.get("project") or "项目"),
                                pending_id,
                                str(existing.payload.get("question") or ""),
                                options,
                                selected,
                                error="至少选择一个或输入内容",
                                context=str(existing.payload.get("context") or ""),
                                descriptions=list(
                                    existing.payload.get("descriptions") or []
                                ),
                            ),
                        }
                    answer = "multi_text:" + json.dumps(
                        {"selected": selected, "text": text}, ensure_ascii=False
                    )
                else:
                    if not selected:
                        return {
                            "ok": False,
                            "toast": {"type": "error", "content": "至少选择一个"},
                            "update": multi_card(
                                str(existing.payload.get("project") or "项目"),
                                pending_id,
                                str(existing.payload.get("question") or ""),
                                list(existing.payload.get("options") or []),
                                [],
                                error="至少选择一个",
                                context=str(existing.payload.get("context") or ""),
                                descriptions=list(
                                    existing.payload.get("descriptions") or []
                                ),
                            ),
                        }
                    answer = "multi:" + ",".join(str(index) for index in selected)
                pending = broker.resolve(pending_id, answer, operator)
                if pending is not None:
                    return {
                        "ok": True,
                        "toast": {"type": "success", "content": "已回答"},
                        "update": _done_card_for(pending),
                    }

            if existing.kind == "single_text" and choice.startswith("pick:"):
                try:
                    index = int(choice.split(":", 1)[1])
                except ValueError:
                    index = -1
                picked = store.select_one(pending_id, index)
                if picked is None:
                    response = {
                        "ok": False,
                        "toast": {"type": "error", "content": "选项无效或已过期"},
                    }
                    if not _has_free_text(existing):
                        response["update"] = _card_for(existing)
                    return response
                selected = picked.payload.get("selected")
                options = picked.payload.get("options") or []
                label = ""
                if isinstance(selected, int) and 0 <= selected < len(options):
                    label = redact_text(str(options[selected]), 80)[0]
                content = f"已选择：{label}" if label else "已选择"
                send_notice(f"{content}（输入内容保留，请继续填写后提交）")
                return {
                    "ok": True,
                    "toast": {"type": "info", "content": content},
                }

            if existing.kind == "single_text" and choice == "submit":
                form_value = action_payload.get("form_value") or {}
                options = list(existing.payload.get("options") or [])
                raw_choice = form_value.get("choice_0")
                if raw_choice is None:
                    selected = existing.payload.get("selected")
                else:
                    indices = _choice_indices(raw_choice, len(options))
                    selected = indices[0] if indices else None
                text = str(
                    form_value.get("answer_0")
                    or form_value.get("answer")
                    or action_payload.get("input_value")
                    or ""
                ).strip()
                if text:
                    selected = None
                if selected is None and not text:
                    return {
                        "ok": False,
                        "toast": {
                            "type": "error",
                            "content": "请选择一个选项或输入内容",
                        },
                        "update": single_text_card(
                            str(existing.payload.get("project") or "项目"),
                            pending_id,
                            str(existing.payload.get("question") or ""),
                            options,
                            selected=selected,
                            error="请选择一个选项或输入内容",
                            context=str(existing.payload.get("context") or ""),
                            descriptions=list(
                                existing.payload.get("descriptions") or []
                            ),
                        ),
                    }
                answer = "single_text:" + json.dumps(
                    {"selected": selected, "text": text}, ensure_ascii=False
                )
                pending = broker.resolve(pending_id, answer, operator)
                if pending is not None:
                    return {
                        "ok": True,
                        "toast": {"type": "success", "content": "已回答"},
                        "update": _done_card_for(pending),
                    }

            if existing.kind == "text" and choice == "submit_text":
                form_value = action_payload.get("form_value") or {}
                text = str(
                    form_value.get("answer")
                    or action_payload.get("input_value")
                    or ""
                ).strip()
                if not text:
                    project_name = str(existing.payload.get("project") or "项目")
                    question = str(existing.payload.get("question") or "")
                    context = str(existing.payload.get("context") or "")
                    if existing.kind == "single_text":
                        card = text_card(
                            project_name,
                            pending_id,
                            question,
                            error="请输入内容",
                            context=context,
                        )
                    else:
                        card = text_card(
                            project_name,
                            pending_id,
                            question,
                            error="请输入内容",
                            context=context,
                        )
                    return {
                        "ok": False,
                        "toast": {"type": "error", "content": "请输入内容"},
                        "update": card,
                    }
                pending = broker.resolve(pending_id, "text:" + text, operator)
                if pending is not None:
                    return {
                        "ok": True,
                        "toast": {"type": "success", "content": "已回答"},
                        "update": _done_card_for(pending),
                    }

        pending = broker.resolve(pending_id, choice, operator)
        if pending is None:
            existing = store.get(pending_id)
            if existing is not None:
                if existing.status == "open" and _has_free_text(existing):
                    return {"ok": True, "toast": {"type": "info", "content": "已处理"}}
                return {
                    "ok": True,
                    "toast": {"type": "info", "content": "已处理"},
                    "update": _card_for(existing),
                }
            return {
                "ok": False,
                "toast": {"type": "error", "content": "已过期或已处理"},
            }

        return {
            "ok": True,
            "toast": {"type": "success", "content": _outcome_for(pending, choice)},
            "update": _done_card_for(pending),
        }

    return handle


def _make_transport(
    config: Config,
    broker: PendingBroker,
    store: PendingStore,
    deduper: EventDeduper,
    progress: ProgressController | None = None,
    manager_holder: dict[str, Any] | None = None,
    setup: Any = None,
) -> FeishuTransport:
    holder: dict[str, FeishuTransport] = {}

    def notify(chat_id: str, text: str) -> None:
        transport = holder.get("transport")
        if transport is None:
            return

        def send() -> None:
            try:
                transport.send_text(chat_id, text)
            except Exception:
                pass

        threading.Thread(target=send, daemon=True).start()

    handler = make_action_handler(
        config,
        broker,
        store,
        deduper,
        notify=notify,
        progress=progress,
        manager_holder=manager_holder,
        transport_holder=holder,
        setup=setup,
    )
    transport = FeishuTransport(config, handler)
    holder["transport"] = transport
    return transport


def cmd_run(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    config = load_config(project)
    config.require_feishu()
    config.require_operator_whitelist()

    chat_id = args.chat_id or config.chat_id_for(project)
    if not chat_id:
        raise SystemExit(
            f"没有为项目 {project} 配置飞书群。\n"
            f"在 {config.config_path} 里添加：\n"
            f'[projects."{project}"]\nchat_id = "oc_..."\n'
            "或用 --chat-id 指定。"
        )

    acquire_single_instance_lock(config.state_dir)
    store = PendingStore(config.state_dir / "pending.json")
    # A previous process is gone, so its in-memory waiters are gone too.
    store.expire_open()
    deduper = EventDeduper(config.state_dir / "event-dedupe.json")
    broker = PendingBroker(store)
    progress = ProgressController(config)
    transport = _make_transport(config, broker, store, deduper, progress=progress)
    progress.attach(transport)

    async def run() -> str:
        broker.bind_loop(asyncio.get_running_loop())
        transport.start()
        host = ClaudeHost(
            config,
            project,
            chat_id,
            transport,
            store,
            broker,
            permission_mode=args.permission_mode,
            progress=progress,
        )
        try:
            return await host.run(args.prompt, resume=args.resume)
        except Exception as exc:
            try:
                from .router import status_card

                await asyncio.to_thread(
                    transport.send_card,
                    chat_id,
                    status_card(host.project_name, "bridge 错误", str(exc), "red"),
                )
            except Exception:
                pass
            raise
        finally:
            transport.stop()

    try:
        session_id = asyncio.run(run())
    except KeyboardInterrupt:
        print("\n已中断。", file=sys.stderr)
        return 130

    print(f"session_id={session_id or 'unknown'}")
    print(f"state_dir={config.state_dir}")
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    from .init_wizard import run_init

    return run_init(Path(args.project).expanduser().resolve())


def cmd_hook(args: argparse.Namespace) -> int:
    from .hook import main as hook_main

    return hook_main([str(args.event)])


def cmd_mcp(_args: argparse.Namespace) -> int:
    from .mcp_server import main as mcp_main

    return mcp_main()


def cmd_hooks(args: argparse.Namespace) -> int:
    project = Path(args.project).expanduser().resolve()
    if args.action == "install":
        result = install_hooks(project)
        config = load_config(project)
        if not config.chat_id_for(project):
            print(
                "提示：该项目尚未绑定飞书群，hooks 已安装但远程功能会回退本地；"
                "请先在群里完成初始化。",
                file=sys.stderr,
            )
    elif args.action == "uninstall":
        result = uninstall_hooks(project)
    else:
        result = hooks_status(project)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_remote(args: argparse.Namespace) -> int:
    project = Path(args.project).expanduser().resolve()
    state = default_state_dir()
    action = str(args.action)
    if action == "toggle":
        action = "off" if load_mode(state) == "remote" else "on"

    if action == "status":
        config = load_config(project)
        print(
            json.dumps(
                {
                    "mode": load_mode(state),
                    "projects": list_hook_projects(state),
                    "serve": "running" if serve_healthy(config) else "stopped",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if action == "on":
        config = load_config(project)
        if str(project) not in list_hook_projects(state):
            install_hooks(project)
        if not config.explicit_chat_id_for(project):
            print(
                "提示：该项目尚未绑定飞书群，远程卡片会回退本地；"
                "请先在群里完成初始化。",
                file=sys.stderr,
            )
        save_mode(state, "remote")
        apply_hook_mode(state, "remote")
        gstack.set_destructive_guard(False)
        serve_ok = ensure_serve(config)
        print("远程模式已开启：权限/问题/进度将走飞书。", flush=True)
        print("计划审批请用 MCP“批准/修改”问题卡。", flush=True)
        from . import autostart as autostart_mod

        if not autostart_mod.enabled(state):
            print(
                "提示：autostart 未开启：登录后不会自动启动 serve，"
                "运行中崩溃也不会自愈；可先运行 "
                f'`feishu-bridge autostart on --project "{project}"`。',
                file=sys.stderr,
                flush=True,
            )
        if not serve_ok:
            print(
                "警告：bridge serve 未能就绪（启动失败或超时）；"
                f"查看 {config.state_dir / 'serve.log'}。",
                file=sys.stderr,
            )
        print(
            "请重启本地 Claude Code 会话（`claude --continue`）"
            "以禁用原生 AskUserQuestion，然后就可以离开。",
            flush=True,
        )
        print("离开前可运行 `feishu-bridge doctor` 确认全绿。", flush=True)
        return 0

    save_mode(state, "local")
    apply_hook_mode(state, "local")
    gstack.set_destructive_guard(True)
    print("本地模式已恢复：hooks 立即停止发飞书，原生权限/进度恢复。", flush=True)
    print(
        "建议重启/continue 本地 Claude Code 会话以恢复原生 AskUserQuestion。",
        flush=True,
    )
    return 0


def cmd_mode(args: argparse.Namespace) -> int:
    state = default_state_dir()
    action = str(args.action)
    if action == "status":
        print(
            json.dumps(
                {
                    "mode": load_mode(state),
                    "projects": list_hook_projects(state),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    save_mode(state, action)
    apply_hook_mode(state, action)
    gstack.set_destructive_guard(action == "local")
    if action == "remote":
        print("已切换到远程模式。", flush=True)
        print(
            "请重启本地 Claude Code 会话（可用 `claude --continue`）"
            "以禁用原生 AskUserQuestion。",
            flush=True,
        )
        print("权限/问题/进度将走飞书；计划审批使用飞书 MCP 问题卡。", flush=True)
    else:
        print("已切换到本地模式：hooks 立即停止发飞书，原生弹窗恢复。", flush=True)
        print(
            "若刚在远程模式，请重启/continue 本地 Claude Code 会话"
            "以恢复原生 AskUserQuestion。",
            flush=True,
        )
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    project = Path(args.project).expanduser().resolve()
    config = load_config(project)
    report = collect_checks(config, project)
    if getattr(args, "json", False):
        print(json.dumps(report.to_json(), ensure_ascii=False, indent=2))
    else:
        print(report.render())
    return report.exit_code


def cmd_setup(args: argparse.Namespace) -> int:
    config = load_config(Path.cwd())
    if not config.app_id or not config.app_secret:
        print("缺少飞书凭证，无法启动配置模式。", file=sys.stderr)
        print(f"请创建 {config.state_dir / '.env'} 并写入：", file=sys.stderr)
        print("  FEISHU_APP_ID=cli_xxxxxxxx", file=sys.stderr)
        print("  FEISHU_APP_SECRET=xxxxxxxx", file=sys.stderr)
        print("（也可以使用同名环境变量。）", file=sys.stderr)
        return 1

    setup = SetupState(config.state_dir / "setup-state.json")
    setup.start(getattr(args, "ttl", 900))
    print("配置模式已开启（15 分钟内有效）。", flush=True)
    print("1. 把机器人拉进项目群", flush=True)
    print("2. @机器人 发送项目目录绝对路径（或提交初始化卡）", flush=True)
    print("首个发送者会自动加入白名单；绑定完成后自动结束配置模式。", flush=True)

    try:
        status, _ = control_request(
            config.state_dir, "GET", "/health", timeout=1.0
        )
    except SystemExit:
        status = 0
    if status == 200:
        print("bridge serve 已在运行，无需重启。", flush=True)
        return 0

    print("启动 bridge serve…", flush=True)
    return cmd_serve(argparse.Namespace(port=getattr(args, "port", 8765)))


def cmd_setup_status(args: argparse.Namespace) -> int:
    config = load_config(Path.cwd())
    data = SetupState(config.state_dir / "setup-state.json").describe()
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    config = load_config(Path.cwd())
    config.require_feishu()
    config.require_operator_whitelist()

    acquire_single_instance_lock(config.state_dir)
    note = previous_exit_note(config.state_dir)
    if note:
        print(f"[bridge] {note}", file=sys.stderr, flush=True)
    write_running(config.state_dir)
    store = PendingStore(config.state_dir / "pending.json")
    store.expire_open()
    deduper = EventDeduper(config.state_dir / "event-dedupe.json")
    broker = PendingBroker(store)
    progress = ProgressController(config)
    setup = SetupState(config.state_dir / "setup-state.json")
    manager_holder: dict[str, Any] = {}
    transport = _make_transport(
        config,
        broker,
        store,
        deduper,
        progress=progress,
        manager_holder=manager_holder,
        setup=setup,
    )
    progress.attach(transport)
    manager = SessionManager(config, transport, store, broker, progress=progress)
    manager_holder["manager"] = manager
    onboarding = OnboardingState(config.state_dir / "onboarding.json")
    hook_service = HookService(
        config, transport, store, broker, progress, loop=None
    )
    transport.on_message = make_message_handler(
        config,
        manager,
        transport,
        deduper,
        progress=progress,
        onboarding=onboarding,
        setup=setup,
        local_active=hook_service.has_active_local,
        broker=broker,
    )
    transport.on_bot_added = make_bot_added_handler(
        config, transport, onboarding=onboarding, setup=setup
    )
    scanner = (
        OnboardingScanner(
            config,
            transport,
            onboarding,
            interval_s=config.onboarding_scan_interval_s,
        )
        if config.onboarding_scan
        else None
    )
    control: ControlServer | None = None

    async def run() -> None:
        nonlocal control
        loop = asyncio.get_running_loop()
        stop_event = asyncio.Event()
        broker.bind_loop(loop)
        manager.bind_loop(loop)
        hook_service.loop = loop
        transport.start()
        if scanner is not None:
            scanner.start()
        control = ControlServer(
            config.state_dir,
            config,
            manager,
            port=args.port,
            on_shutdown=lambda: loop.call_soon_threadsafe(stop_event.set),
            on_hook=hook_service.handle,
        )
        port = control.start()
        print(f"bridge serve 已启动")
        print(f"  control   : http://127.0.0.1:{port}")
        print(f"  state_dir : {config.state_dir}")
        print("  Ctrl+C 或 `bridge.main stop` 停止")
        try:
            await stop_event.wait()
        finally:
            if scanner is not None:
                scanner.stop()
            control.stop()
            manager.shutdown()
            transport.stop()

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        write_stopped(config.state_dir, "keyboard_interrupt", clean=True)
        print("\n已停止。", file=sys.stderr)
    except BaseException as exc:
        write_stopped(
            config.state_dir, f"{type(exc).__name__}: {exc}", clean=False
        )
        raise
    else:
        write_stopped(config.state_dir, "shutdown", clean=True)
    return 0


def cmd_start(args: argparse.Namespace) -> int:
    config = load_config(args.project)
    payload = {
        "project": str(Path(args.project).resolve()),
        "prompt": args.prompt,
        "permission_mode": args.permission_mode,
    }
    status, body = control_request(config.state_dir, "POST", "/sessions", payload)
    if status == 0:
        print(body.get("error", "控制端口不可达"), file=sys.stderr)
        return 1
    print(json.dumps(body, ensure_ascii=False, indent=2))
    return 0 if 200 <= status < 300 else 1


def cmd_stop(args: argparse.Namespace) -> int:
    config = load_config(args.project)
    status, body = control_request(config.state_dir, "POST", "/shutdown", {})
    if status == 0:
        print(body.get("error", "控制端口不可达"), file=sys.stderr)
        return 1
    print(json.dumps(body, ensure_ascii=False))
    return 0 if 200 <= status < 300 else 1


def cmd_stop_session(args: argparse.Namespace) -> int:
    config = load_config(args.project)
    status, body = control_request(
        config.state_dir, "POST", "/stop", {"id": args.session_id}
    )
    if status == 0:
        print(body.get("error", "控制端口不可达"), file=sys.stderr)
        return 1
    print(json.dumps(body, ensure_ascii=False, indent=2))
    return 0 if 200 <= status < 300 else 1


def cmd_sessions(args: argparse.Namespace) -> int:
    config = load_config(args.project)
    status, body = control_request(config.state_dir, "GET", "/sessions")
    if status == 0:
        print(body.get("error", "控制端口不可达"), file=sys.stderr)
        return 1
    if status != 200:
        print(body.get("error", f"HTTP {status}"), file=sys.stderr)
        return 1
    sessions = body.get("sessions") or []
    if not sessions:
        print("没有会话。")
        return 0
    for item in sessions:
        session = item.get("session_id") or "-"
        print(
            f"{item['id'][:8]}  {item['state']:7}  {item['display_name']}"
            f"  session={session[:8]}"
        )
    return 0


def cmd_autostart(args: argparse.Namespace) -> int:
    from . import autostart

    if args.action == "on":
        result = autostart.enable(Path(args.project), port=args.port)
    elif args.action == "off":
        result = autostart.disable()
    else:
        result = autostart.status()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_events(args: argparse.Namespace) -> int:
    config = load_config(args.project)
    events = read_recent_events(config.state_dir, args.limit, args.session)
    if not events:
        print("没有事件。")
        return 0
    for event in events:
        print(format_event(event))
    return 0


def cmd_watch(args: argparse.Namespace) -> int:
    config = load_config(args.project)
    interval = max(0.5, float(args.interval))
    try:
        while True:
            status, body = control_request(config.state_dir, "GET", "/sessions")
            sessions = body.get("sessions") if status == 200 else []
            events = read_recent_events(config.state_dir, args.events)
            print("\033[2J\033[H", end="")
            print(
                f"Feishu Bridge — {time.strftime('%Y-%m-%d %H:%M:%S')}"
                "  (Ctrl+C 退出)"
            )
            if status == 200:
                print(format_sessions(sessions or []))
            else:
                print(f"serve 未运行：{body.get('error', '不可达')}")
            print("\n最近事件：")
            for event in events:
                print(format_event(event))
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\n退出。")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    config = load_config(args.project)
    store = PendingStore(config.state_dir / "pending.json")
    print(f"state_dir : {config.state_dir}")
    print(f"config    : {config.config_path}")
    print(f"projects  :")
    for path, chat_id in sorted(config.project_chats.items()):
        print(f"  {path} -> {chat_id}")
    if config.default_chat_id:
        print(f"default   : {config.default_chat_id}")
    print(f"whitelist : {len(config.allowed_open_ids)} 个 open_id")
    open_items = store.open_items()
    print(f"pending   : {len(open_items)}")
    for item in open_items:
        created = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(item.created_at))
        print(f"  {item.id[:8]} {item.kind:10} {created} session={item.session_id[:12]}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="feishu-bridge", description="Feishu Dev Bridge (C2)")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="运行一轮 Claude，并把 HITL 事件发到飞书")
    run.add_argument("--project", default=".", help="项目根目录")
    run.add_argument("--prompt", required=True, help="发给 Claude 的任务")
    run.add_argument("--chat-id", default=None, help="覆盖项目对应的飞书群")
    run.add_argument("--resume", default=None, help="恢复一个已有的 SDK session")
    run.add_argument(
        "--permission-mode",
        default="default",
        choices=["default", "plan", "acceptEdits", "bypassPermissions", "dontAsk", "auto"],
        help="Claude 权限模式（plan 用于计划审阅）",
    )
    run.set_defaults(func=cmd_run)

    serve = sub.add_parser("serve", help="常驻：一个飞书连接，托管多个 Claude 会话")
    serve.add_argument("--port", type=int, default=8765, help="控制端口（仅 loopback）")
    serve.set_defaults(func=cmd_serve)

    init = sub.add_parser("init", help="交互式安装/初始化向导")
    init.add_argument("--project", default=".", help="项目根目录")
    init.set_defaults(func=cmd_init)

    hook = sub.add_parser("hook", help="Claude Code hook 内部入口")
    hook.add_argument(
        "event",
        choices=[
            "pretooluse",
            "posttooluse",
            "posttoolusefailure",
            "sessionstart",
            "userpromptsubmit",
            "stop",
        ],
    )
    hook.set_defaults(func=cmd_hook)

    mcp = sub.add_parser("mcp", help="stdio MCP server（本地会话 ask_user）")
    mcp.set_defaults(func=cmd_mcp)

    hooks = sub.add_parser("hooks", help="本地 Claude Code 会话接入：install/uninstall/status")
    hooks.add_argument("action", choices=["install", "uninstall", "status"])
    hooks.add_argument("--project", default=".", help="项目根目录")
    hooks.set_defaults(func=cmd_hooks)

    mode = sub.add_parser("mode", help="本地/远程模式：local / remote / status")
    mode.add_argument("action", choices=["local", "remote", "status"])
    mode.set_defaults(func=cmd_mode)

    remote = sub.add_parser("remote", help="一条命令切换远程/本地：on / off / toggle / status")
    remote.add_argument("action", choices=["on", "off", "toggle", "status"])
    remote.add_argument("--project", default=".", help="项目根目录")
    remote.set_defaults(func=cmd_remote)

    doctor = sub.add_parser(
        "doctor", help="就绪自检：凭证/白名单/绑定/serve/hooks/MCP 一次检查"
    )
    doctor.add_argument("--project", default=".", help="项目根目录")
    doctor.add_argument("--json", action="store_true", help="输出 JSON")
    doctor.set_defaults(func=cmd_doctor)

    setup = sub.add_parser("setup", help="一条命令进入配置模式（自动白名单 + 群绑定）")
    setup.add_argument("--ttl", type=int, default=900, help="配置模式有效期（秒）")
    setup.add_argument("--port", type=int, default=8765, help="控制端口（仅 loopback）")
    setup.set_defaults(func=cmd_setup)

    setup_status = sub.add_parser("setup-status", help="查看配置模式状态")
    setup_status.set_defaults(func=cmd_setup_status)

    start = sub.add_parser("start", help="向 serve 提交一个新的 Claude 会话")
    start.add_argument("--project", default=".", help="项目根目录")
    start.add_argument("--prompt", required=True, help="发给 Claude 的任务")
    start.add_argument(
        "--permission-mode",
        default="default",
        choices=["default", "plan", "acceptEdits", "bypassPermissions", "dontAsk", "auto"],
        help="Claude 权限模式（plan 用于计划审阅）",
    )
    start.set_defaults(func=cmd_start)

    sessions = sub.add_parser("sessions", help="列出 serve 中的会话")
    sessions.add_argument("--project", default=".", help="项目根目录")
    sessions.set_defaults(func=cmd_sessions)

    stop = sub.add_parser("stop", help="停止 serve 进程")
    stop.add_argument("--project", default=".", help="项目根目录")
    stop.set_defaults(func=cmd_stop)

    stop_session = sub.add_parser("stop-session", help="停止一个会话")
    stop_session.add_argument("session_id", help="完整 id 或唯一前缀")
    stop_session.add_argument("--project", default=".", help="项目根目录")
    stop_session.set_defaults(func=cmd_stop_session)

    autostart = sub.add_parser("autostart", help="开机自启：on / off / status")
    autostart.add_argument("action", choices=["on", "off", "status"])
    autostart.add_argument("--project", default=".", help="项目根目录（on 时使用）")
    autostart.add_argument("--port", type=int, default=8765, help="serve 控制端口")
    autostart.set_defaults(func=cmd_autostart)

    events = sub.add_parser("events", help="查看最近事件")
    events.add_argument("--project", default=".", help="项目根目录")
    events.add_argument("--limit", type=int, default=30)
    events.add_argument("--session", default=None, help="只看某个 session_id")
    events.set_defaults(func=cmd_events)

    watch = sub.add_parser("watch", help="终端实时查看会话与事件")
    watch.add_argument("--project", default=".", help="项目根目录")
    watch.add_argument("--interval", type=float, default=1.0, help="刷新间隔（秒）")
    watch.add_argument("--events", type=int, default=15, help="显示最近事件条数")
    watch.set_defaults(func=cmd_watch)

    status = sub.add_parser("status", help="查看配置与待决项")
    status.add_argument("--project", default=".", help="项目根目录")
    status.set_defaults(func=cmd_status)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
