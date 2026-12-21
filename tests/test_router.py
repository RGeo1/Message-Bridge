import json

from bridge.router import (
    multi_card,
    multi_question_card,
    permission_card,
    plan_card,
    progress_card,
    question_card,
    single_text_card,
    summarize_tool_input,
    text_card,
)


def _walk(elements):
    for element in elements or []:
        yield element
        if element.get("tag") == "form":
            yield from _walk(element.get("elements"))
        for column in element.get("columns") or []:
            yield from _walk(column.get("elements"))


def _values(card):
    return [
        element["value"]
        for element in _walk(card["body"]["elements"])
        if element.get("tag") == "button" and isinstance(element.get("value"), dict)
    ]


def _card_text(card):
    parts = []
    for element in _walk(card["body"]["elements"]):
        if element.get("tag") == "markdown":
            parts.append(str(element.get("content") or ""))
        for field in element.get("fields") or []:
            parts.append(str((field.get("text") or {}).get("content") or ""))
        if element.get("tag") == "button":
            parts.append(str((element.get("text") or {}).get("content") or ""))
        if element.get("tag") in {"input", "select_static", "multi_select_static"}:
            parts.append(str((element.get("placeholder") or {}).get("content") or ""))
    return "\n".join(part for part in parts if part)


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
    body = _card_text(card)
    assert "已选 **1** 项" in body
    assert "✓ B" in body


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
    forms = [element for element in card["body"]["elements"] if element.get("tag") == "form"]
    assert forms
    inputs = [item for item in forms[0]["elements"] if item.get("tag") == "input"]
    assert [item["name"] for item in inputs] == ["answer_0", "answer_1"]
    buttons = [item for item in forms[0]["elements"] if item.get("tag") == "button"]
    assert buttons and buttons[0]["value"]["choice"] == "submit"


def test_text_card_has_input_and_submit():
    card = text_card("demo", "pid5", "输入修改意见")
    forms = [element for element in card["body"]["elements"] if element.get("tag") == "form"]
    assert forms
    inputs = [item for item in forms[0]["elements"] if item.get("tag") == "input"]
    assert inputs and inputs[0]["name"] == "answer"
    values = _values(card)
    assert {"pending_id": "pid5", "choice": "cancel"} in values


def test_question_card_keeps_long_question_and_option():
    long_question = "问" * 1500
    long_option = "选项" * 40
    card = question_card("demo", "pid8", long_question, [long_option])
    body = _card_text(card)
    assert long_question in body
    assert long_option in body
    assert "已截断" not in body


def test_question_card_truncates_only_beyond_limit():
    card = question_card("demo", "pid9", "问" * 2100, ["A"])
    body = _card_text(card)
    assert "问" * 2000 in body
    assert "已截断" in body


def test_multi_question_keeps_long_titles():
    long_title = "细" * 1500
    card = multi_question_card(
        "demo", "pid10", [{"question": long_title, "options": ["A"]}]
    )
    assert long_title in _card_text(card)


def test_select_option_keeps_long_text():
    long_option = "选" * 90
    card = single_text_card("demo", "pid11", "q", [long_option])
    selects = [
        element
        for element in _walk(card["body"]["elements"])
        if element.get("tag") in {"select_static", "multi_select_static"}
    ]
    assert selects
    contents = [option["text"]["content"] for option in selects[0]["options"]]
    assert long_option in contents


def test_question_card_shows_context():
    card = question_card(
        "demo",
        "pid20",
        "批准吗？",
        ["批准", "修改"],
        context="方案要点：新增 /release；影响：会打 tag 并发 Release",
    )
    body = _card_text(card)
    assert "上下文" in body
    assert "方案要点" in body
    assert body.index("方案要点") < body.index("批准吗")


def test_question_card_shows_option_descriptions():
    card = question_card(
        "demo",
        "pid22",
        "选哪个？",
        ["发布", "仅本地"],
        descriptions=["会提交、打 tag 并发 Release", "只改本地文件，不推送"],
    )
    body = _card_text(card)
    assert "选项说明" in body
    assert "会提交、打 tag 并发 Release" in body
    assert "只改本地文件，不推送" in body
    assert body.index("选哪个？") < body.index("选项说明")


def test_multi_question_shows_per_question_descriptions():
    card = multi_question_card(
        "demo",
        "pid23",
        [
            {
                "question": "方案？",
                "options": ["A", "B"],
                "descriptions": ["方案 A 的代价", "方案 B 的代价"],
            }
        ],
    )
    body = _card_text(card)
    assert "方案 A 的代价" in body
    assert "方案 B 的代价" in body


def test_multi_question_with_descriptions_stays_under_limit():
    questions = [
        {
            "question": "问" * 2500,
            "options": ["选" * 100] * 5,
            "descriptions": ["说" * 120] * 5,
        }
        for _ in range(5)
    ]
    card = multi_question_card(
        "demo", "pid24", questions, context="上" * 1500
    )
    size = len(json.dumps(card, ensure_ascii=False).encode("utf-8"))
    assert size < 30 * 1024


def test_single_text_card_shows_context():
    card = single_text_card("demo", "pid21", "q", ["A"], context="上下文示例")
    assert "上下文示例" in _card_text(card)


def test_multi_question_card_stays_under_feishu_limit():
    questions = [
        {"question": "问" * 2500, "options": ["选" * 100] * 5}
        for _ in range(5)
    ]
    card = multi_question_card("demo", "pid13", questions)
    size = len(json.dumps(card, ensure_ascii=False).encode("utf-8"))
    assert size < 30 * 1024
    assert "问" * 1000 in _card_text(card)


def test_multi_question_card_with_context_stays_under_limit():
    questions = [
        {"question": "问" * 2500, "options": ["选" * 100] * 5}
        for _ in range(5)
    ]
    card = multi_question_card(
        "demo", "pid14", questions, context="上" * 3000
    )
    size = len(json.dumps(card, ensure_ascii=False).encode("utf-8"))
    assert size < 30 * 1024


def test_plan_card_keeps_long_plan():
    plan = "步" * 2500
    card = plan_card("demo", "pid12", plan)
    assert plan in _card_text(card)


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
    body = _card_text(compact)
    assert compact["header"]["title"]["content"] == "进度"
    assert compact["header"]["subtitle"]["content"] == "demo · abcd"
    assert "运行中" in body
    assert "1m05s" in body
    assert "最近" in body
    assert "最近动作" not in body

    detailed = progress_card(
        "demo", "demo · abcd", "运行中", 65, ["Read: a.py", "Edit: b.py"], 3,
        style="detailed",
    )
    body = _card_text(detailed)
    assert "工具调用" in body
    assert "3 次" in body
    assert "最近动作" in body
    assert "Edit: b.py" in body
