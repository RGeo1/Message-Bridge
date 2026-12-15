from bridge.commands import Command, parse_command, strip_mentions


def test_strip_mentions_removes_placeholders():
    assert strip_mentions("@_user_1  /help") == "/help"
    assert strip_mentions("@_user_1 @_user_2 /run  a b") == "/run  a b"
    assert strip_mentions("no mention") == "no mention"


def test_parse_run_with_task():
    assert parse_command("@_user_1 /run 实现 X") == Command("run", "实现 X")


def test_parse_commands_without_args():
    assert parse_command("@_user_1 /sessions") == Command("sessions", "")
    assert parse_command("@_user_1 /help") == Command("help", "")
    assert parse_command("@_user_1 /stop abcd1234") == Command("stop", "abcd1234")
    assert parse_command("@_user_1 /progress") == Command("progress", "")
    assert parse_command("@_user_1 /progress style detailed") == Command(
        "progress", "style detailed"
    )


def test_parse_unknown_command():
    assert parse_command("@_user_1 /deploy now") == Command("unknown", "/deploy now")
    assert parse_command("plain text") == Command("unknown", "plain text")
    assert parse_command("") == Command("unknown", "")


def test_parse_is_case_insensitive_for_command_name():
    assert parse_command("@_user_1 /RUN task") == Command("run", "task")
