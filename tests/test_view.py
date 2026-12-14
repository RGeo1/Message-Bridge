import json
from pathlib import Path

from bridge.view import format_event, format_sessions, read_recent_events


def _write_events(path: Path, events: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(event) for event in events) + "\n", encoding="utf-8"
    )


def test_read_recent_events_limits_and_filters(tmp_path: Path):
    _write_events(
        tmp_path / "events.jsonl",
        [
            {"ts": 1, "type": "init", "session_id": "s1", "project": "a"},
            {"ts": 2, "type": "tool_use", "session_id": "s2", "project": "b", "tool": "Bash"},
            {"ts": 3, "type": "result", "session_id": "s1", "project": "a", "summary": "done"},
        ],
    )

    recent = read_recent_events(tmp_path, limit=2)
    assert [event["ts"] for event in recent] == [2, 3]

    only_s1 = read_recent_events(tmp_path, limit=10, session_id="s1")
    assert [event["ts"] for event in only_s1] == [1, 3]


def test_format_event_marks_errors_and_includes_tool():
    result = format_event(
        {
            "ts": 0,
            "type": "result",
            "project": "demo",
            "session_id": "abcdef12",
            "summary": "boom",
            "is_error": True,
        }
    )
    assert "ERROR" in result and "boom" in result and "abcdef12" in result

    tool = format_event(
        {"ts": 0, "type": "tool_use", "project": "demo", "session_id": "s", "tool": "PowerShell"}
    )
    assert "PowerShell" in tool


def test_format_sessions_empty_and_rows():
    assert "没有会话" in format_sessions([])
    text = format_sessions(
        [
            {
                "id": "1234567890",
                "state": "running",
                "display_name": "demo · 1234",
                "session_id": "abcdef1234",
            }
        ]
    )
    assert "running" in text and "demo · 1234" in text
