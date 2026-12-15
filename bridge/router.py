"""Card rendering and outbound summaries.

Everything sent to Feishu passes through `redact_text`. Permission cards never
show file contents, diffs or command output — only a short, redacted summary.
"""

from __future__ import annotations

from typing import Any, Iterable

from .redact import redact_text

MAX_OPTION_LABEL = 24
BUTTONS_PER_ROW = 3


def summarize_tool_input(tool_name: str, tool_input: dict[str, Any], limit: int = 400) -> tuple[str, bool]:
    """Return a short, safe description of a permission request."""
    tool = (tool_name or "").lower()
    if tool in {"bash", "powershell"}:
        raw = str(tool_input.get("command") or tool_input.get("description") or "")
    elif tool in {"write", "edit", "multiedit", "notebookedit"}:
        raw = str(tool_input.get("file_path") or tool_input.get("path") or "")
    elif tool in {"read", "glob", "grep"}:
        raw = str(
            tool_input.get("file_path")
            or tool_input.get("pattern")
            or tool_input.get("path")
            or ""
        )
    elif tool in {"webfetch", "websearch"}:
        raw = str(tool_input.get("url") or tool_input.get("query") or "")
    else:
        keys = ", ".join(sorted(tool_input.keys()))
        raw = f"参数: {keys}" if keys else ""
    text, changed = redact_text(raw, limit)
    return text, changed


def _card(title: str, template: str, body: str, buttons: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    elements: list[dict[str, Any]] = [{"tag": "markdown", "content": body}]
    for row in _chunk(buttons or [], BUTTONS_PER_ROW):
        elements.append({"tag": "action", "actions": row})
    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": title},
            "template": template,
        },
        "elements": elements,
    }


def _chunk(items: list[Any], size: int) -> Iterable[list[Any]]:
    for index in range(0, len(items), size):
        yield items[index : index + size]


def _button(label: str, choice: str, pending_id: str, style: str = "default") -> dict[str, Any]:
    return {
        "tag": "button",
        "text": {"tag": "plain_text", "content": label[:MAX_OPTION_LABEL]},
        "type": style,
        "value": {"pending_id": pending_id, "choice": choice},
    }


def permission_card(project_name: str, pending_id: str, tool_name: str, summary: str) -> dict[str, Any]:
    body = (
        f"**工具**: `{tool_name}`\n"
        f"**请求**: {summary or '（无摘要）'}\n\n"
        "允许这次调用吗？"
    )
    return _card(
        f"权限请求 · {project_name}",
        "orange",
        body,
        [
            _button("允许", "allow", pending_id, "primary"),
            _button("拒绝", "deny", pending_id, "danger"),
        ],
    )


def question_card(
    project_name: str, pending_id: str, question: str, options: list[str]
) -> dict[str, Any]:
    safe_question, _ = redact_text(question, 500)
    lines = [safe_question or "（问题为空）"]
    for index, option in enumerate(options):
        safe_option, _ = redact_text(str(option), 200)
        lines.append(f"{index + 1}. {safe_option}")
    buttons = [
        _button(str(option), f"option:{index}", pending_id, "primary" if index == 0 else "default")
        for index, option in enumerate(options)
    ]
    buttons.append(_button("取消回答", "cancel", pending_id, "danger"))
    return _card(f"需要确认 · {project_name}", "blue", "\n".join(lines), buttons)


def plan_card(project_name: str, pending_id: str, plan_text: str) -> dict[str, Any]:
    safe_plan, changed = redact_text(plan_text, 1200)
    body = safe_plan or "（计划为空）"
    if changed:
        body += "\n\n_计划已做脱敏/截断处理。_"
    return _card(
        f"计划审阅 · {project_name}",
        "blue",
        body,
        [
            _button("批准", "approve", pending_id, "primary"),
            _button("拒绝", "reject", pending_id, "danger"),
        ],
    )


def multi_card(
    project_name: str,
    pending_id: str,
    question: str,
    options: list[str],
    selected: list[int] | None = None,
    error: str = "",
) -> dict[str, Any]:
    safe_question, _ = redact_text(question, 500)
    selected_set = set(selected or [])
    lines = [safe_question or "（问题为空）", ""]
    for index, option in enumerate(options):
        safe_option, _ = redact_text(str(option), 200)
        mark = "✓" if index in selected_set else "○"
        lines.append(f"{mark} {safe_option}")
    if error:
        lines.append(f"\n**{error}**")

    buttons = []
    for index, option in enumerate(options):
        mark = "✓ " if index in selected_set else "○ "
        buttons.append(
            _button(
                mark + str(option),
                f"toggle:{index}",
                pending_id,
                "primary" if index in selected_set else "default",
            )
        )
    buttons.append(_button("提交", "submit", pending_id, "primary"))
    buttons.append(_button("取消回答", "cancel", pending_id, "danger"))
    return _card(f"多选 · {project_name}", "blue", "\n".join(lines), buttons)


def _raw_card(title: str, template: str, elements: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": title},
            "template": template,
        },
        "elements": elements,
    }


def _text_form(
    pending_id: str, choice: str = "submit_text", label: str = "提交文本"
) -> dict[str, Any]:
    return {
        "tag": "form",
        "name": "answer_form",
        "elements": [
            {
                "tag": "input",
                "name": "answer",
                "placeholder": {"tag": "plain_text", "content": "也可以直接输入回答"},
                "max_length": 1000,
            },
            {
                "tag": "button",
                "name": "submit",
                "text": {"tag": "plain_text", "content": label},
                "type": "primary",
                "action_type": "form_submit",
                "value": {"pending_id": pending_id, "choice": choice},
            },
        ],
    }


def _select_component(q_index: int, question: dict[str, Any]) -> dict[str, Any]:
    options = [
        {
            "text": {"tag": "plain_text", "content": str(option)[:60]},
            "value": str(index),
        }
        for index, option in enumerate(question.get("options") or [])
    ]
    return {
        "tag": (
            "multi_select_static"
            if question.get("multi_select")
            else "select_static"
        ),
        "name": f"choice_{q_index}",
        "placeholder": {"tag": "plain_text", "content": f"Q{q_index + 1} 请选择"},
        "options": options,
    }


def _select_form(
    pending_id: str, questions: list[dict[str, Any]]
) -> dict[str, Any]:
    elements: list[dict[str, Any]] = []
    for q_index, question in enumerate(questions):
        elements.append(_select_component(q_index, question))
        if question.get("allow_free_text"):
            elements.append(
                {
                    "tag": "input",
                    "name": f"answer_{q_index}",
                    "placeholder": {
                        "tag": "plain_text",
                        "content": f"Q{q_index + 1} 自定义补充（与选择互斥）",
                    },
                    "max_length": 1000,
                }
            )
    elements.append(
        {
            "tag": "button",
            "name": "submit",
            "text": {"tag": "plain_text", "content": "提交"},
            "type": "primary",
            "action_type": "form_submit",
            "value": {"pending_id": pending_id, "choice": "submit"},
        }
    )
    return {"tag": "form", "name": "answers_form", "elements": elements}


def single_text_card(
    project_name: str,
    pending_id: str,
    question: str,
    options: list[str],
    selected: int | None = None,
    error: str = "",
) -> dict[str, Any]:
    safe_question, _ = redact_text(question, 500)
    body = safe_question or "（问题为空）"
    body += "\n\n_从下拉选择，或在输入框补充；两者互斥（文本优先）；点「提交」生效。_"
    if error:
        body += f"\n\n**{error}**"

    questions = [
        {
            "question": safe_question,
            "options": options,
            "multi_select": False,
            "allow_free_text": True,
        }
    ]
    elements: list[dict[str, Any]] = [
        {"tag": "markdown", "content": body},
        _select_form(pending_id, questions),
        {
            "tag": "action",
            "actions": [
                {
                    "tag": "button",
                    "text": {"tag": "plain_text", "content": "取消回答"},
                    "type": "danger",
                    "value": {"pending_id": pending_id, "choice": "cancel"},
                }
            ],
        },
    ]
    return _raw_card(f"单选或输入 · {project_name}", "blue", elements)


def multi_text_card(
    project_name: str,
    pending_id: str,
    question: str,
    options: list[str],
    selected: list[int] | None = None,
    error: str = "",
) -> dict[str, Any]:
    safe_question, _ = redact_text(question, 500)
    body = safe_question or "（问题为空）"
    body += "\n\n_从下拉多选，或在输入框补充；两者互斥（文本优先）；点「提交」生效。_"
    if error:
        body += f"\n\n**{error}**"

    questions = [
        {
            "question": safe_question,
            "options": options,
            "multi_select": True,
            "allow_free_text": True,
        }
    ]
    elements: list[dict[str, Any]] = [
        {"tag": "markdown", "content": body},
        _select_form(pending_id, questions),
        {
            "tag": "action",
            "actions": [
                {
                    "tag": "button",
                    "text": {"tag": "plain_text", "content": "取消回答"},
                    "type": "danger",
                    "value": {"pending_id": pending_id, "choice": "cancel"},
                }
            ],
        },
    ]
    return _raw_card(f"多选或输入 · {project_name}", "blue", elements)


def multi_question_card(
    project_name: str,
    pending_id: str,
    questions: list[dict[str, Any]],
    error: str = "",
) -> dict[str, Any]:
    intro = f"**共 {len(questions)} 个问题**，答完后点「提交」。"
    if error:
        intro += f"\n\n**{error}**"
    has_free_text = any(bool(question.get("allow_free_text")) for question in questions)
    if has_free_text:
        intro += (
            "\n\n_带输入框的题目：在下方下拉中选择，或在输入框补充；"
            "两者互斥（文本优先）；点「提交」生效。_"
        )
    elements: list[dict[str, Any]] = [{"tag": "markdown", "content": intro}]

    for q_index, question in enumerate(questions):
        options = list(question.get("options") or [])
        multi = bool(question.get("multi_select"))
        selected = question.get("selected")
        if multi:
            selected_set = set(selected or [])
        elif isinstance(selected, int):
            selected_set = {selected}
        else:
            selected_set = set()

        safe_question, _ = redact_text(str(question.get("question") or ""), 300)
        lines = [f"**Q{q_index + 1}. {safe_question}**"]
        if has_free_text:
            lines.append("_在下方下拉中选择，或在输入框补充；两者互斥（文本优先）。_")
            elements.append({"tag": "markdown", "content": "\n".join(lines)})
            continue
        for o_index, option in enumerate(options):
            safe_option, _ = redact_text(str(option), 100)
            mark = "✓" if o_index in selected_set else "○"
            lines.append(f"{mark} {safe_option}")
        elements.append({"tag": "markdown", "content": "\n".join(lines)})

        buttons = []
        for o_index, option in enumerate(options):
            mark = "✓ " if o_index in selected_set else "○ "
            choice = f"{'toggle' if multi else 'pick'}:{q_index}:{o_index}"
            buttons.append(
                _button(
                    mark + str(option),
                    choice,
                    pending_id,
                    "primary" if o_index in selected_set else "default",
                )
            )
        for row in _chunk(buttons, BUTTONS_PER_ROW):
            elements.append({"tag": "action", "actions": row})

    if has_free_text:
        elements.append(_select_form(pending_id, questions))
        elements.append(
            {
                "tag": "action",
                "actions": [_button("取消回答", "cancel", pending_id, "danger")],
            }
        )
    else:
        elements.append(
            {
                "tag": "action",
                "actions": [
                    _button("提交", "submit", pending_id, "primary"),
                    _button("取消回答", "cancel", pending_id, "danger"),
                ],
            }
        )
    return _raw_card(f"多问题 · {project_name}", "blue", elements)


def text_card(
    project_name: str,
    pending_id: str,
    question: str,
    placeholder: str = "请输入回答",
    error: str = "",
) -> dict[str, Any]:
    safe_question, _ = redact_text(question, 500)
    body = safe_question or "（问题为空）"
    if error:
        body += f"\n\n**{error}**"
    form = {
        "tag": "form",
        "name": "answer_form",
        "elements": [
            {
                "tag": "input",
                "name": "answer",
                "placeholder": {"tag": "plain_text", "content": placeholder[:100]},
                "max_length": 1000,
            },
            {
                "tag": "button",
                "name": "submit",
                "text": {"tag": "plain_text", "content": "提交"},
                "type": "primary",
                "action_type": "form_submit",
                "value": {"pending_id": pending_id, "choice": "submit_text"},
            },
        ],
    }
    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": f"输入回答 · {project_name}"},
            "template": "blue",
        },
        "elements": [
            {"tag": "markdown", "content": body},
            form,
            {
                "tag": "action",
                "actions": [
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": "取消回答"},
                        "type": "danger",
                        "value": {"pending_id": pending_id, "choice": "cancel"},
                    }
                ],
            },
        ],
    }


def status_card(project_name: str, status: str, detail: str, template: str = "grey") -> dict[str, Any]:
    safe_detail, _ = redact_text(detail, 800)
    body = f"**状态**: {status}\n\n{safe_detail}"
    return _card(f"回合状态 · {project_name}", template, body)


def done_card(project_name: str, kind: str, outcome: str, detail: str = "") -> dict[str, Any]:
    template = "green" if outcome in {"已允许", "已批准", "已回答"} else "red"
    safe_detail, _ = redact_text(detail, 300)
    body = f"**{kind}**: {outcome}"
    if safe_detail:
        body += f"\n\n{safe_detail}"
    return _card(f"已处理 · {project_name}", template, body)


def _format_elapsed(seconds: float) -> str:
    total = int(max(0.0, seconds))
    if total < 60:
        return f"{total}s"
    minutes, sec = divmod(total, 60)
    if minutes < 60:
        return f"{minutes}m{sec:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h{minutes:02d}m"


def progress_card(
    project_name: str,
    label: str,
    state: str,
    elapsed_s: float,
    actions: list[str],
    tool_count: int,
    style: str = "compact",
    detail: str = "",
    template: str = "blue",
    title_prefix: str = "进度",
    session_key: str | None = None,
) -> dict[str, Any]:
    """Progress / started / finished card. Never includes code or diffs."""
    safe_label, _ = redact_text(label, 80)
    lines = [
        f"**状态**: {state}",
        f"**会话**: {safe_label}",
        f"**已运行**: {_format_elapsed(elapsed_s)}",
    ]
    if style == "detailed":
        lines.append(f"**工具调用**: {tool_count} 次")
        if actions:
            lines.append("**最近动作**:")
            for action in list(actions)[-3:]:
                safe_action, _ = redact_text(str(action), 120)
                lines.append(f"- {safe_action}")
    elif actions:
        safe_action, _ = redact_text(str(actions[-1]), 120)
        lines.append(f"**最近**: {safe_action}")
    if detail:
        safe_detail, _ = redact_text(detail, 400)
        lines.append("")
        lines.append(safe_detail)
    buttons = None
    if session_key:
        buttons = [
            {
                "tag": "button",
                "text": {"tag": "plain_text", "content": "停止"},
                "type": "danger",
                "value": {"action": "stop_session", "session_id": session_key},
            }
        ]
    return _card(
        f"{title_prefix} · {project_name}", template, "\n".join(lines), buttons
    )
