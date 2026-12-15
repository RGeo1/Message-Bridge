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


def single_text_card(
    project_name: str,
    pending_id: str,
    question: str,
    options: list[str],
    selected: int | None = None,
    error: str = "",
) -> dict[str, Any]:
    safe_question, _ = redact_text(question, 500)
    lines = [safe_question or "（问题为空）", ""]
    for index, option in enumerate(options):
        safe_option, _ = redact_text(str(option), 200)
        mark = "✓" if index == selected else "○"
        lines.append(f"{mark} {safe_option}")
    lines.append("")
    lines.append("_选择一个选项，也可以补充文本，最后点「提交」。_")
    if error:
        lines.append(f"**{error}**")

    elements: list[dict[str, Any]] = [
        {"tag": "markdown", "content": "\n".join(lines)}
    ]
    buttons = []
    for index, option in enumerate(options):
        mark = "✓ " if index == selected else "○ "
        buttons.append(
            _button(
                mark + str(option),
                f"pick:{index}",
                pending_id,
                "primary" if index == selected else "default",
            )
        )
    for row in _chunk(buttons, BUTTONS_PER_ROW):
        elements.append({"tag": "action", "actions": row})
    elements.append(_text_form(pending_id, choice="submit", label="提交"))
    elements.append(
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
        }
    )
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
    selected_set = set(selected or [])
    lines = [safe_question or "（问题为空）", ""]
    for index, option in enumerate(options):
        safe_option, _ = redact_text(str(option), 200)
        mark = "✓" if index in selected_set else "○"
        lines.append(f"{mark} {safe_option}")
    if error:
        lines.append(f"\n**{error}**")

    elements: list[dict[str, Any]] = [{"tag": "markdown", "content": "\n".join(lines)}]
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
    for row in _chunk(buttons, BUTTONS_PER_ROW):
        elements.append({"tag": "action", "actions": row})
    elements.append(_text_form(pending_id, choice="submit", label="提交"))
    elements.append(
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
        }
    )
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
        for o_index, option in enumerate(options):
            safe_option, _ = redact_text(str(option), 100)
            mark = "✓" if o_index in selected_set else "○"
            lines.append(f"{mark} {safe_option}")
        if question.get("allow_free_text"):
            lines.append("_选项与下方补充二选一；填写补充会忽略选项。_")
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
        form_elements: list[dict[str, Any]] = []
        for q_index, question in enumerate(questions):
            if not question.get("allow_free_text"):
                continue
            form_elements.append(
                {
                    "tag": "input",
                    "name": f"answer_{q_index}",
                    "placeholder": {
                        "tag": "plain_text",
                        "content": f"Q{q_index + 1} 自行补充（与选项互斥）",
                    },
                    "max_length": 1000,
                }
            )
        form_elements.append(
            {
                "tag": "button",
                "name": "submit",
                "text": {"tag": "plain_text", "content": "提交"},
                "type": "primary",
                "action_type": "form_submit",
                "value": {"pending_id": pending_id, "choice": "submit"},
            }
        )
        elements.append({"tag": "form", "name": "answers_form", "elements": form_elements})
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
