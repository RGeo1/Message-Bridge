from bridge.help import HELP_TOPICS, help_card, unconfigured_card, welcome_text


def _card_text(card: dict) -> str:
    parts = []
    for element in card.get("body", {}).get("elements") or []:
        if element.get("tag") == "markdown":
            parts.append(str(element.get("content") or ""))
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


def test_unconfigured_card_explains_setup():
    card = unconfigured_card()
    text = _card_text(card)
    assert card["header"]["title"]["content"] == "需要配置"
    assert "config.toml" in text
    assert "allowed_open_ids" in text


def test_welcome_text_mentions_project():
    assert "demo" in welcome_text("demo")
