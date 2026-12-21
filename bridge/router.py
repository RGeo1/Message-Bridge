"""Card rendering and outbound summaries.

Everything sent to Feishu passes through `redact_text`. Permission cards never
show file contents, diffs or command output — only a short, redacted summary.

Cards use the Card 2.0 schema (`schema: "2.0"`). Form submits return
`form_value` but not the button `value`; `main.make_action_handler` resolves
those by the card's message id.
"""

from __future__ import annotations

from typing import Any

from .card2 import (
    button,
    card2,
    form,
    grey,
    hr,
    input_field,
    md,
    meta,
    select_field,
    submit_button,
)
from .redact import redact_text

# Display limits: keep the full context of questions/options whenever possible.
# Answers are mapped by index, so these limits only affect what the user reads.
MAX_OPTION_LABEL = 100
MAX_QUESTION_CHARS = 2000
MAX_PER_QUESTION_CHARS = 2000
MAX_PLAN_CHARS = 3000
MAX_CARD_DETAIL = 1500
MAX_CONTEXT_CHARS = 3000
MAX_OPTION_DESC_CHARS = 60
# Total question text in one multi-question card, so the card JSON stays well
# under Feishu's 30KB cap (5 x 2000 CJK chars alone would be ~42KB).
TOTAL_QUESTION_BUDGET = 5000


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


def _safe(text: str, limit: int) -> str:
    return redact_text(text or "", limit)[0]


def _context_elements(context: str) -> list[dict[str, Any]]:
    """Decision context shown above the question, so the card stands alone."""
    if not context:
        return []
    return [md(f"**上下文**\n{_safe(context, MAX_CONTEXT_CHARS)}"), hr()]


def _has_descriptions(descriptions: list[str] | None) -> bool:
    return bool(descriptions) and any(
        str(desc or "").strip() for desc in descriptions
    )


def _display_options(
    options: list[str], descriptions: list[str] | None
) -> list[str]:
    """Number the options when descriptions exist, so the two blocks match."""
    if not _has_descriptions(descriptions):
        return [str(option) for option in options]
    return [f"{index + 1}. {option}" for index, option in enumerate(options)]


def _description_elements(
    options: list[str], descriptions: list[str] | None
) -> list[dict[str, Any]]:
    """Explain each option so the choice does not depend on the label alone."""
    if not _has_descriptions(descriptions):
        return []
    lines: list[str] = []
    for index in range(len(options)):
        desc = descriptions[index] if index < len(descriptions) else ""
        desc = str(desc or "").strip()
        if not desc:
            continue
        lines.append(f"{index + 1}. {_safe(desc, MAX_OPTION_DESC_CHARS)}")
    if not lines:
        return []
    return [md("**选项说明**\n" + "\n".join(lines)), hr()]


def _option_button(label: str, choice: str, pending_id: str, style: str = "default") -> dict[str, Any]:
    return button(
        _safe(label, MAX_OPTION_LABEL),
        {"pending_id": pending_id, "choice": choice},
        style,
    )


def _cancel_button(pending_id: str) -> dict[str, Any]:
    return button("取消", {"pending_id": pending_id, "choice": "cancel"})


def permission_card(project_name: str, pending_id: str, tool_name: str, summary: str) -> dict[str, Any]:
    elements: list[dict[str, Any]] = [
        md("Claude 正在等待你的授权。"),
        *meta([("工具", f"`{tool_name}`"), ("项目", project_name)]),
        hr(),
        md(f"**操作**\n{_safe(summary or '（无摘要）', 400)}"),
        grey("仅展示脱敏摘要，不包含文件内容、命令输出或密钥。"),
        button("拒绝", {"pending_id": pending_id, "choice": "deny"}),
        button("允许", {"pending_id": pending_id, "choice": "allow"}, "primary"),
    ]
    return card2("权限请求", project_name, "orange", elements)


def question_card(
    project_name: str,
    pending_id: str,
    question: str,
    options: list[str],
    context: str = "",
    descriptions: list[str] | None = None,
) -> dict[str, Any]:
    elements: list[dict[str, Any]] = [
        *_context_elements(context),
        md(_safe(question or "（问题为空）", MAX_QUESTION_CHARS)),
        *_description_elements(options, descriptions),
        grey("点选后立即提交。"),
    ]
    display = _display_options(options, descriptions)
    for index, option in enumerate(display):
        elements.append(
            _option_button(str(option), f"option:{index}", pending_id, "primary")
        )
    elements.append(_cancel_button(pending_id))
    return card2("需要选择", project_name, "blue", elements)


def say_target_card(
    project_name: str,
    pending_id: str,
    candidates: list[dict[str, Any]],
    text_preview: str,
) -> dict[str, Any]:
    elements: list[dict[str, Any]] = [
        md(f"**将发送**\n{_safe(text_preview, 500)}"),
        hr(),
        md("**选择目标会话**"),
    ]
    for index, item in enumerate(candidates):
        elements.append(
            md(
                f"{index + 1}. **{_safe(str(item.get('label') or ''), 100)}** — "
                f"{_safe(str(item.get('description') or ''), 80)}"
            )
        )
    elements.append(hr())
    for index, item in enumerate(candidates):
        elements.append(
            button(
                f"{index + 1}. {_safe(str(item.get('label') or ''), 60)}",
                {"pending_id": pending_id, "choice": f"say:{item.get('key')}"},
                "primary",
            )
        )
    elements.append(_cancel_button(pending_id))
    return card2("选择会话", project_name, "blue", elements)


def takeover_card(
    project_name: str,
    pending_id: str,
    session_label: str,
    task: str,
) -> dict[str, Any]:
    elements: list[dict[str, Any]] = [
        md(f"**将接管会话**\n{_safe(session_label, 120)}"),
        md(f"**任务**\n{_safe(task, 500)}"),
        md(
            "**注意**\n"
            "- 本地 Claude Code 窗口会被关闭\n"
            "- 仅空闲会话可接管；执行中的不能接管\n"
            "- 待确认的操作会丢失，但对话上下文完整保留\n"
            "- 接管后权限/计划走飞书卡；结束后可 `claude --continue` 回到本地"
        ),
        button(
            "确认接管",
            {"pending_id": pending_id, "choice": "confirm"},
            "primary",
        ),
        _cancel_button(pending_id),
    ]
    return card2("接管会话", project_name, "orange", elements)


def plan_card(project_name: str, pending_id: str, plan_text: str) -> dict[str, Any]:
    safe_plan, changed = redact_text(plan_text, MAX_PLAN_CHARS)
    elements: list[dict[str, Any]] = [
        grey("批准后将按此计划执行；拒绝后可让 Claude 修订。"),
        hr(),
        md(safe_plan or "（计划为空）"),
    ]
    if changed:
        elements.append(grey("计划已做脱敏/截断处理。"))
    elements.extend(
        [
            button("拒绝", {"pending_id": pending_id, "choice": "reject"}),
            button("批准执行", {"pending_id": pending_id, "choice": "approve"}, "primary"),
        ]
    )
    return card2("计划审阅", project_name, "violet", elements)


def multi_card(
    project_name: str,
    pending_id: str,
    question: str,
    options: list[str],
    selected: list[int] | None = None,
    error: str = "",
    context: str = "",
    descriptions: list[str] | None = None,
) -> dict[str, Any]:
    selected_set = set(selected or [])
    elements: list[dict[str, Any]] = [
        *_context_elements(context),
        md(_safe(question or "（问题为空）", MAX_QUESTION_CHARS)),
        *_description_elements(options, descriptions),
        grey("可多选；选好后点「提交」。"),
    ]
    if selected_set:
        elements.append(md(f"已选 **{len(selected_set)}** 项。"))
    if error:
        elements.append(grey(error))

    display = _display_options(options, descriptions)
    for index, option in enumerate(display):
        mark = "✓ " if index in selected_set else ""
        elements.append(
            _option_button(
                mark + str(option),
                f"toggle:{index}",
                pending_id,
                "primary" if index in selected_set else "default",
            )
        )
    elements.append(button("提交", {"pending_id": pending_id, "choice": "submit"}, "primary"))
    elements.append(_cancel_button(pending_id))
    return card2("多选", project_name, "blue", elements)


def _select_component(q_index: int, question: dict[str, Any]) -> dict[str, Any]:
    return select_field(
        f"choice_{q_index}",
        f"Q{q_index + 1} 请选择",
        [str(option) for option in (question.get("options") or [])],
        multi=bool(question.get("multi_select")),
    )


def _select_form(
    pending_id: str, questions: list[dict[str, Any]]
) -> dict[str, Any]:
    elements: list[dict[str, Any]] = []
    for q_index, question in enumerate(questions):
        elements.append(_select_component(q_index, question))
        if question.get("allow_free_text"):
            elements.append(
                input_field(
                    f"answer_{q_index}",
                    f"Q{q_index + 1} 自定义补充（与选择互斥）",
                )
            )
    elements.append(
        submit_button(
            "提交",
            value={"pending_id": pending_id, "choice": "submit"},
        )
    )
    return form("answers_form", elements)


def single_text_card(
    project_name: str,
    pending_id: str,
    question: str,
    options: list[str],
    selected: int | None = None,
    error: str = "",
    context: str = "",
    descriptions: list[str] | None = None,
) -> dict[str, Any]:
    elements: list[dict[str, Any]] = [
        *_context_elements(context),
        md(_safe(question or "（问题为空）", MAX_QUESTION_CHARS)),
        *_description_elements(options, descriptions),
        grey("从下拉选择或补充文本；两者只取其一，文本优先。"),
    ]
    if error:
        elements.append(grey(error))
    questions = [
        {
            "question": question,
            "options": _display_options(options, descriptions),
            "multi_select": False,
            "allow_free_text": True,
        }
    ]
    elements.append(_select_form(pending_id, questions))
    elements.append(_cancel_button(pending_id))
    return card2("选择或补充", project_name, "blue", elements)


def multi_text_card(
    project_name: str,
    pending_id: str,
    question: str,
    options: list[str],
    selected: list[int] | None = None,
    error: str = "",
    context: str = "",
    descriptions: list[str] | None = None,
) -> dict[str, Any]:
    elements: list[dict[str, Any]] = [
        *_context_elements(context),
        md(_safe(question or "（问题为空）", MAX_QUESTION_CHARS)),
        *_description_elements(options, descriptions),
        grey("从下拉多选或补充文本；两者只取其一，文本优先。"),
    ]
    if error:
        elements.append(grey(error))
    questions = [
        {
            "question": question,
            "options": _display_options(options, descriptions),
            "multi_select": True,
            "allow_free_text": True,
        }
    ]
    elements.append(_select_form(pending_id, questions))
    elements.append(_cancel_button(pending_id))
    return card2("多选或补充", project_name, "blue", elements)


def multi_question_card(
    project_name: str,
    pending_id: str,
    questions: list[dict[str, Any]],
    error: str = "",
    context: str = "",
) -> dict[str, Any]:
    has_free_text = any(bool(question.get("allow_free_text")) for question in questions)
    elements: list[dict[str, Any]] = [
        *_context_elements(context),
        grey(f"共 {len(questions)} 题 · 全部答完后一次提交。"),
    ]
    if has_free_text:
        elements.append(grey("带下拉的题：选择或补充文本，文本优先。"))
    if error:
        elements.append(grey(error))

    context_chars = min(len(context or ""), MAX_CONTEXT_CHARS)
    desc_chars = sum(
        min(len(str(desc or "")), MAX_OPTION_DESC_CHARS) + 3
        for question in questions
        for desc in (question.get("descriptions") or [])
    )
    # Descriptions add one rendered line per option; reserve room for that
    # element overhead beyond their raw character count.
    reserve = 1000 if desc_chars else 0
    budget = max(
        1500,
        TOTAL_QUESTION_BUDGET - context_chars - min(desc_chars, 2000) - reserve,
    )
    per_question_limit = min(
        MAX_PER_QUESTION_CHARS,
        max(300, budget // max(1, len(questions))),
    )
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

        elements.append(hr())
        elements.append(
            md(
                f"**Q{q_index + 1}. "
                f"{_safe(str(question.get('question') or ''), per_question_limit)}**"
            )
        )
        elements.extend(
            _description_elements(options, question.get("descriptions") or [])
        )
        if multi:
            elements.append(grey("可多选"))
        if question.get("allow_free_text"):
            continue

        display = _display_options(options, question.get("descriptions") or [])
        for o_index, option in enumerate(display):
            mark = "✓ " if o_index in selected_set else ""
            elements.append(
                _option_button(
                    mark + str(option),
                    f"{'toggle' if multi else 'pick'}:{q_index}:{o_index}",
                    pending_id,
                    "primary" if o_index in selected_set else "default",
                )
            )

    if has_free_text:
        display_questions = []
        for question in questions:
            options = list(question.get("options") or [])
            display_questions.append(
                {
                    **question,
                    "options": _display_options(
                        options, question.get("descriptions") or []
                    ),
                }
            )
        elements.append(_select_form(pending_id, display_questions))
        elements.append(_cancel_button(pending_id))
    else:
        elements.append(
            button("提交", {"pending_id": pending_id, "choice": "submit"}, "primary")
        )
        elements.append(_cancel_button(pending_id))
    return card2("多个问题", project_name, "blue", elements)


def text_card(
    project_name: str,
    pending_id: str,
    question: str,
    placeholder: str = "请输入回答",
    error: str = "",
    context: str = "",
) -> dict[str, Any]:
    elements: list[dict[str, Any]] = [
        *_context_elements(context),
        md(_safe(question or "（问题为空）", MAX_QUESTION_CHARS)),
        grey("输入后点「提交」。"),
    ]
    if error:
        elements.append(grey(error))
    elements.append(
        form(
            "answer_form",
            [
                input_field("answer", placeholder[:100]),
                submit_button(
                    "提交",
                    value={"pending_id": pending_id, "choice": "submit_text"},
                ),
            ],
        )
    )
    elements.append(_cancel_button(pending_id))
    return card2("输入回答", project_name, "blue", elements)


def status_card(project_name: str, status: str, detail: str, template: str = "grey") -> dict[str, Any]:
    elements: list[dict[str, Any]] = [
        md(_safe(detail, 800) or "（无详情）"),
        grey("会话已结束。"),
    ]
    return card2(status, project_name, template, elements)


def done_card(project_name: str, kind: str, outcome: str, detail: str = "") -> dict[str, Any]:
    if outcome in {"已允许", "已批准", "已回答"}:
        template = "green"
    elif outcome in {"已停止", "已过期"}:
        template = "grey"
    else:
        template = "red"
    elements: list[dict[str, Any]] = [
        *meta([("类型", kind), ("结果", outcome)]),
    ]
    safe_detail = _safe(detail, 300)
    if safe_detail:
        elements.extend([hr(), md(safe_detail)])
    elements.append(grey("操作已记录。"))
    return card2(outcome, project_name, template, elements)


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
    safe_label = _safe(label, 80)
    elements: list[dict[str, Any]] = [
        *meta(
            [
                ("状态", state),
                ("已运行", _format_elapsed(elapsed_s)),
                ("会话", safe_label),
                ("工具调用", f"{tool_count} 次"),
            ]
        )
    ]
    if actions:
        elements.append(hr())
        if style == "detailed":
            lines = ["**最近动作**"]
            for action in list(actions)[-3:]:
                lines.append(f"- {_safe(str(action), 120)}")
            elements.append(md("\n".join(lines)))
        else:
            elements.append(md(f"**最近**\n{_safe(str(actions[-1]), 120)}"))
    if detail:
        elements.extend([hr(), md(_safe(detail, MAX_CARD_DETAIL))])
    elements.append(grey("进度只包含工具名和文件名摘要，不含代码。"))
    if session_key:
        elements.append(
            button(
                "停止会话",
                {"action": "stop_session", "session_id": session_key},
                "danger",
            )
        )
    return card2(f"{title_prefix}", safe_label or project_name, template, elements)
