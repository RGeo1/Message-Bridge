"""Card 2.0 (CardKit) primitives.

Verified against a live Feishu app: full-width buttons return `action.value`,
and form submits return `form_value` with the field names below. Card 2.0 form
submits do NOT return the button `value`, so callers resolve the pending item
by the card's message id.
"""

from __future__ import annotations

from typing import Any, Iterable


def card2(
    title: str,
    subtitle: str,
    template: str,
    elements: list[dict[str, Any]],
) -> dict[str, Any]:
    header: dict[str, Any] = {
        "title": {"tag": "plain_text", "content": title},
        "template": template,
    }
    if subtitle:
        header["subtitle"] = {"tag": "plain_text", "content": subtitle}
    return {
        "schema": "2.0",
        "config": {"wide_screen_mode": True},
        "header": header,
        "body": {"elements": elements},
    }


def md(content: str) -> dict[str, Any]:
    return {"tag": "markdown", "content": content}


def hr() -> dict[str, Any]:
    return {"tag": "hr"}


def grey(content: str) -> dict[str, Any]:
    return {"tag": "markdown", "content": f"<font color='grey'>{content}</font>"}


def _chunk(items: list[Any], size: int) -> Iterable[list[Any]]:
    for index in range(0, len(items), size):
        yield items[index : index + size]


def meta(items: list[tuple[str, str]], per_row: int = 2) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for group in _chunk(items, per_row):
        columns = [
            {
                "tag": "column",
                "width": "weighted",
                "weight": 1,
                "elements": [md(f"**{label}**\n{value}")],
            }
            for label, value in group
        ]
        rows.append({"tag": "column_set", "columns": columns})
    return rows


def button(
    label: str,
    value: dict[str, Any],
    style: str = "default",
    width: str = "fill",
) -> dict[str, Any]:
    return {
        "tag": "button",
        "text": {"tag": "plain_text", "content": label},
        "type": style,
        "width": width,
        "value": value,
    }


def input_field(
    name: str,
    placeholder: str,
    *,
    default_value: str | None = None,
    max_length: int = 1000,
) -> dict[str, Any]:
    element: dict[str, Any] = {
        "tag": "input",
        "name": name,
        "placeholder": {"tag": "plain_text", "content": placeholder},
        "max_length": max_length,
    }
    if default_value is not None:
        element["default_value"] = default_value
    return element


def select_field(
    name: str,
    placeholder: str,
    options: list[str],
    *,
    multi: bool = False,
) -> dict[str, Any]:
    return {
        "tag": "multi_select_static" if multi else "select_static",
        "name": name,
        "placeholder": {"tag": "plain_text", "content": placeholder},
        "options": [
            {
                "text": {"tag": "plain_text", "content": str(option)[:100]},
                "value": str(index),
            }
            for index, option in enumerate(options)
        ],
    }


def form(name: str, elements: list[dict[str, Any]]) -> dict[str, Any]:
    return {"tag": "form", "name": name, "elements": elements}


def submit_button(
    label: str,
    *,
    name: str = "submit",
    value: dict[str, Any] | None = None,
) -> dict[str, Any]:
    button: dict[str, Any] = {
        "tag": "button",
        "name": name,
        "text": {"tag": "plain_text", "content": label},
        "type": "primary",
        "width": "fill",
        "form_action_type": "submit",
    }
    if value is not None:
        button["value"] = value
    return button
