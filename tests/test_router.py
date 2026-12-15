from bridge.router import (
    multi_card,
    multi_question_card,
    permission_card,
    plan_card,
    progress_card,
    question_card,
    summarize_tool_input,
    text_card,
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


def test_multi_card_marks_selected_and_has_submit():
    card = multi_card("demo", "pid4", "选多个", ["A", "B"], [1])
    values = _values(card)
    assert {"pending_id": "pid4", "choice": "toggle:0"} in values
    assert {"pending_id": "pid4", "choice": "toggle:1"} in values
    assert {"pending_id": "pid4", "choice": "submit"} in values
    body = card["elements"][0]["content"]
    assert "○ A" in body and "✓ B" in body


def test_multi_question_card_has_per_question_choices():
    card = multi_question_card(
        "demo",
        "pid6",
        [
            {"question": "方案？", "options": ["A", "B"], "multi_select": False, "selected": 1},
            {"question": "模块？", "options": ["X", "Y"], "multi_select": True, "selected": [0]},
        ],
    )
    values = _values(card)
    assert {"pending_id": "pid6", "choice": "pick:0:0"} in values
    assert {"pending_id": "pid6", "choice": "pick:0:1"} in values
    assert {"pending_id": "pid6", "choice": "toggle:1:0"} in values
    assert {"pending_id": "pid6", "choice": "toggle:1:1"} in values
    assert {"pending_id": "pid6", "choice": "submit"} in values


def test_multi_question_card_with_free_text_has_form_inputs():
    card = multi_question_card(
        "demo",
        "pid7",
        [
            {
                "question": "q1",
                "options": ["A"],
                "multi_select": False,
                "allow_free_text": True,
                "selected": None,
            },
            {
                "question": "q2",
                "options": ["X"],
                "multi_select": True,
                "allow_free_text": True,
                "selected": [],
            },
        ],
    )
    forms = [element for element in card["elements"] if element.get("tag") == "form"]
    assert forms
    inputs = [item for item in forms[0]["elements"] if item.get("tag") == "input"]
    assert [item["name"] for item in inputs] == ["answer_0", "answer_1"]
    buttons = [item for item in forms[0]["elements"] if item.get("tag") == "button"]
    assert buttons and buttons[0]["value"]["choice"] == "submit"


def test_text_card_has_input_and_submit():
    card = text_card("demo", "pid5", "输入修改意见")
    forms = [element for element in card["elements"] if element.get("tag") == "form"]
    assert forms
    inputs = [item for item in forms[0]["elements"] if item.get("tag") == "input"]
    assert inputs and inputs[0]["name"] == "answer"
    values = _values(card)
    assert {"pending_id": "pid5", "choice": "cancel"} in values


def test_write_summary_hides_content():
    summary, _ = summarize_tool_input(
        "Write", {"file_path": "src/app.py", "content": "print('secret code')"}
    )
    assert "src/app.py" in summary
    assert "secret code" not in summary


def test_bash_summary_redacts_secret():
    fake = "sk-" + "a" * 12
    summary, _ = summarize_tool_input("Bash", {"command": "token=" + fake + " run"})
    assert fake not in summary


def test_progress_card_stop_button():
    card = progress_card(
        "demo",
        "demo · abcd",
        "运行中",
        10,
        ["Read: a.py"],
        1,
        session_key="abcd1234",
    )
    assert {"action": "stop_session", "session_id": "abcd1234"} in _values(card)

    plain = progress_card("demo", "demo · abcd", "运行中", 10, [], 0)
    assert _values(plain) == []


def test_progress_card_styles():
    compact = progress_card(
        "demo", "demo · abcd", "运行中", 65, ["Read: a.py"], 3, style="compact"
    )
    body = compact["elements"][0]["content"]
    assert compact["header"]["title"]["content"] == "进度 · demo"
    assert "运行中" in body
    assert "1m05s" in body
    assert "最近" in body
    assert "工具调用" not in body

    detailed = progress_card(
        "demo", "demo · abcd", "运行中", 65, ["Read: a.py", "Edit: b.py"], 3,
        style="detailed",
    )
    body = detailed["elements"][0]["content"]
    assert "工具调用**: 3 次" in body
    assert "最近动作" in body
    assert "Edit: b.py" in body
