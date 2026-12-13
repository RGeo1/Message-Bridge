from bridge.router import (
    permission_card,
    plan_card,
    question_card,
    summarize_tool_input,
)


def _values(card):
    values = []
    for element in card["elements"]:
        if element.get("tag") == "action":
            values.extend(button["value"] for button in element["actions"])
    return values


def test_permission_card_has_allow_and_deny():
    values = _values(permission_card("demo", "pid1", "Bash", "echo hi"))
    assert {"pending_id": "pid1", "choice": "allow"} in values
    assert {"pending_id": "pid1", "choice": "deny"} in values


def test_question_card_maps_options_and_cancel():
    values = _values(question_card("demo", "pid2", "继续吗？", ["继续", "取消任务"]))
    assert {"pending_id": "pid2", "choice": "option:0"} in values
    assert {"pending_id": "pid2", "choice": "option:1"} in values
    assert {"pending_id": "pid2", "choice": "cancel"} in values


def test_plan_card_has_approve_and_reject():
    values = _values(plan_card("demo", "pid3", "# Plan\n1. do it"))
    assert {"pending_id": "pid3", "choice": "approve"} in values
    assert {"pending_id": "pid3", "choice": "reject"} in values


def test_write_summary_hides_content():
    summary, _ = summarize_tool_input(
        "Write", {"file_path": "src/app.py", "content": "print('secret code')"}
    )
    assert "src/app.py" in summary
    assert "secret code" not in summary


def test_bash_summary_redacts_secret():
    summary, _ = summarize_tool_input("Bash", {"command": "TOKEN=sk-abcdef1234567890 run"})
    assert "sk-abcdef1234567890" not in summary
