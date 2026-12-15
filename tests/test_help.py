from bridge.help import (
    HELP_TOPICS,
    binding_done_card,
    help_card,
    no_permission_card,
    setup_card,
    welcome_text,
)


def _walk(elements):
    for element in elements or []:
        yield element
        if element.get("tag") == "form":
            yield from _walk(element.get("elements"))
        for column in element.get("columns") or []:
            yield from _walk(column.get("elements"))


def _card_text(card: dict) -> str:
    parts = []
    for element in _walk(card.get("body", {}).get("elements")):
        if element.get("tag") == "markdown":
            parts.append(str(element.get("content") or ""))
        for field in element.get("fields") or []:
            parts.append(str((field.get("text") or {}).get("content") or ""))
        if element.get("tag") == "button":
            parts.append(str((element.get("text") or {}).get("content") or ""))
    return "\n".join(parts)


def test_full_help_lists_every_command_and_example():
    card = help_card("demo")
    text = _card_text(card)
    assert card["header"]["title"]["content"] == "使用说明"
    assert card["header"]["subtitle"]["content"] == "demo"
    for topic in HELP_TOPICS.values():
        assert topic["usage"] in text
        assert topic["examples"][0] in text


def test_topic_help_shows_usage_examples_and_notes():
    card = help_card("demo", topic="run")
    text = _card_text(card)
    assert card["header"]["title"]["content"] == "/run 发起任务"
    assert "/run <任务>" in text
    assert "/run 实现登录页" in text
    assert "4000" in text


def test_unknown_topic_falls_back_to_full_help():
    card = help_card("demo", topic="nope")
    assert card["header"]["title"]["content"] == "使用说明"


def test_intro_is_prepended():
    card = help_card("demo", intro="没有识别这个命令。")
    assert "没有识别这个命令。" in _card_text(card)


def test_setup_card_has_project_dir_form():
    card = setup_card()
    text = _card_text(card)
    assert card["header"]["title"]["content"] == "初始化配置"
    assert "项目开发目录" in text
    forms = [e for e in card["body"]["elements"] if e.get("tag") == "form"]
    assert forms
    inputs = [e for e in forms[0]["elements"] if e.get("tag") == "input"]
    assert inputs and inputs[0]["name"] == "project_dir"


def test_setup_card_shows_error():
    card = setup_card("目录不存在")
    assert "目录不存在" in _card_text(card)


def test_binding_done_card_mentions_next_steps():
    card = binding_done_card("demo", "E:\\demo", "oc_1")
    text = _card_text(card)
    assert card["header"]["title"]["content"] == "初始化完成"
    assert "/run" in text and "/help" in text
    assert "E:\\demo" in text


def test_no_permission_card_shows_open_id():
    card = no_permission_card("ou_1")
    text = _card_text(card)
    assert card["header"]["title"]["content"] == "无权限初始化"
    assert "ou_1" in text


def test_welcome_text_mentions_project():
    assert "demo" in welcome_text("demo")
