from bridge.redact import redact_secrets, redact_text


def test_code_fence_is_removed():
    text, changed = redact_text("看看这段：\n```python\nprint('hi')\n```\n完成")
    assert changed is True
    assert "print" not in text
    assert "[代码块已省略]" in text


def test_secret_assignment_is_redacted():
    text, changed = redact_text("token=sk-abcdef1234567890")
    assert changed is True
    assert "sk-abcdef1234567890" not in text
    assert "[已脱敏]" in text


def test_truncation_marks_text():
    text, changed = redact_text("x" * 50, limit=10)
    assert changed is True
    assert text.endswith("…（已截断，完整内容见本地会话）")


def test_redact_secrets_keeps_code_and_truncation_intact():
    fake = "sk-" + "b" * 12
    source = f"说明\n```python\nprint('hi')\n```\nkey={fake}\n" + "尾" * 300
    text, changed = redact_secrets(source)
    assert changed is True
    assert "print('hi')" in text
    assert fake not in text
    assert text.endswith("尾" * 300)


def test_clean_text_is_unchanged():
    text, changed = redact_text("继续执行 C0 验证")
    assert text == "继续执行 C0 验证"
    assert changed is False
