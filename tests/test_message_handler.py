import json
import time
from pathlib import Path

from bridge.config import Config
from bridge.idempotency import EventDeduper
from bridge.message_handler import make_bot_added_handler, make_message_handler


class FakeTransport:
    def __init__(self):
        self.sent: list[tuple[str, str]] = []
        self.cards: list[tuple[str, dict]] = []

    def send_text(self, chat_id: str, text: str) -> None:
        self.sent.append((chat_id, text))

    def send_card(self, chat_id: str, card: dict) -> str:
        self.cards.append((chat_id, card))
        return f"om_{len(self.cards)}"


def _card_text(card: dict) -> str:
    parts = []
    for element in card.get("body", {}).get("elements") or []:
        if element.get("tag") == "markdown":
            parts.append(str(element.get("content") or ""))
        if element.get("tag") == "button":
            parts.append(str((element.get("text") or {}).get("content") or ""))
    return "\n".join(parts)


class FakeManager:
    def __init__(self):
        self.submitted: list[tuple[str, str]] = []
        self.records: list[dict] = []
        self.stopped: list[str] = []
        self.stop_error: str | None = None

    def stop(self, session_id: str) -> dict:
        if self.stop_error:
            raise ValueError(self.stop_error)
        self.stopped.append(session_id)
        return {
            "id": "abcd1234efgh",
            "display_name": "demo · abcd",
            "state": "stopped",
        }

    def submit(self, project: str, task: str) -> dict:
        self.submitted.append((project, task))
        return {
            "id": "abcd1234efgh",
            "display_name": "demo · abcd",
            "chat_id": "oc_1",
            "state": "running",
        }

    def list(self) -> list[dict]:
        return list(self.records)


class FakeProgress:
    def __init__(self):
        self.mode = "auto"
        self.style = "compact"
        self.interactions = 0
        self.resets = 0

    def note_interaction(self) -> None:
        self.interactions += 1

    def status_text(self) -> str:
        return "进度模式：auto（来源：config）"

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def set_style(self, style: str) -> None:
        self.style = style

    def reset(self) -> None:
        self.mode = "auto"
        self.style = "compact"
        self.resets += 1


def _setup(tmp_path: Path, progress=None):
    project = tmp_path / "demo"
    project.mkdir()
    config = Config(
        "app",
        "secret",
        tmp_path,
        project_chats={str(project): "oc_1"},
        allowed_open_ids={"ou_ok"},
    )
    manager = FakeManager()
    transport = FakeTransport()
    deduper = EventDeduper(tmp_path / "dedupe.json")
    handler = make_message_handler(
        config, manager, transport, deduper, progress=progress
    )
    return project, manager, transport, handler


def _payload(**overrides) -> dict:
    payload = {
        "event_id": "ev_1",
        "message_id": "om_1",
        "chat_id": "oc_1",
        "chat_type": "group",
        "message_type": "text",
        "sender_type": "user",
        "sender_open_id": "ou_ok",
        "content": json.dumps({"text": "@_user_1 /help"}),
        "mentions": [
            {
                "key": "@_user_1",
                "name": "Bridge",
                "open_id": "ou_bot",
                "mentioned_type": "bot",
            }
        ],
    }
    payload.update(overrides)
    return payload


def test_ignores_bot_sender(tmp_path: Path):
    _, manager, transport, handler = _setup(tmp_path)
    handler(_payload(sender_type="app"))
    assert transport.sent == []
    assert manager.submitted == []


def test_ignores_non_text_and_non_group(tmp_path: Path):
    _, _, transport, handler = _setup(tmp_path)
    handler(_payload(message_type="image"))
    handler(_payload(chat_type="p2p"))
    assert transport.sent == []


def test_ignores_messages_without_bot_mention(tmp_path: Path):
    _, _, transport, handler = _setup(tmp_path)
    handler(_payload(mentions=[]))
    handler(
        _payload(
            mentions=[
                {
                    "key": "@_user_1",
                    "name": "Alice",
                    "open_id": "ou_alice",
                    "mentioned_type": "user",
                }
            ]
        )
    )
    assert transport.sent == []


def test_rejects_non_whitelisted_sender(tmp_path: Path):
    _, manager, transport, handler = _setup(tmp_path)
    handler(_payload(sender_open_id="ou_other"))
    assert transport.sent
    assert "无权限" in transport.sent[0][1]
    assert manager.submitted == []


def test_rejects_unconfigured_chat(tmp_path: Path):
    _, _, transport, handler = _setup(tmp_path)
    handler(_payload(chat_id="oc_other"))
    assert "没有配置项目" in transport.sent[0][1]


def test_help_replies_with_commands(tmp_path: Path):
    _, _, transport, handler = _setup(tmp_path)
    handler(_payload(content=json.dumps({"text": "@_user_1 /help"})))
    assert transport.cards
    text = _card_text(transport.cards[0][1])
    assert "使用说明" in transport.cards[0][1]["header"]["title"]["content"]
    assert "/run" in text and "/progress" in text


def test_run_submits_task(tmp_path: Path):
    project, manager, transport, handler = _setup(tmp_path)
    handler(_payload(content=json.dumps({"text": "@_user_1 /run 实现 X"})))
    assert manager.submitted == [(str(project), "实现 X")]
    assert "已提交" in transport.sent[0][1]


def test_run_without_task_shows_usage(tmp_path: Path):
    _, manager, transport, handler = _setup(tmp_path)
    handler(_payload(content=json.dumps({"text": "@_user_1 /run"})))
    assert transport.cards
    assert "用法" in _card_text(transport.cards[0][1])
    assert manager.submitted == []


def test_run_rejects_too_long_task(tmp_path: Path):
    _, manager, transport, handler = _setup(tmp_path)
    handler(_payload(content=json.dumps({"text": "@_user_1 /run " + "x" * 4001})))
    assert "任务太长" in transport.sent[0][1]
    assert manager.submitted == []


def test_duplicate_message_is_ignored(tmp_path: Path):
    _, manager, transport, handler = _setup(tmp_path)
    payload = _payload(content=json.dumps({"text": "@_user_1 /run 实现 X"}))
    handler(payload)
    handler(payload)
    assert len(manager.submitted) == 1
    assert len(transport.sent) == 1


def test_sessions_filters_by_chat(tmp_path: Path):
    _, manager, transport, handler = _setup(tmp_path)
    now = time.time()
    manager.records = [
        {
            "id": "abcd1234efgh",
            "chat_id": "oc_1",
            "state": "done",
            "started_at": now - 5,
            "display_name": "demo · abcd",
        },
        {
            "id": "ffff0000eeee",
            "chat_id": "oc_2",
            "state": "running",
            "started_at": now,
            "display_name": "other · ffff",
        },
    ]
    handler(_payload(content=json.dumps({"text": "@_user_1 /sessions"})))
    reply = transport.sent[0][1]
    assert "abcd1234" in reply
    assert "ffff0000" not in reply


def test_sessions_with_no_records(tmp_path: Path):
    _, _, transport, handler = _setup(tmp_path)
    handler(_payload(content=json.dumps({"text": "@_user_1 /sessions"})))
    assert "暂无会话" in transport.sent[0][1]


def test_stop_session(tmp_path: Path):
    _, manager, transport, handler = _setup(tmp_path)
    handler(_payload(content=json.dumps({"text": "@_user_1 /stop abcd1234"})))
    assert manager.stopped == ["abcd1234"]
    assert "已停止" in transport.sent[0][1]


def test_stop_without_id_lists_running(tmp_path: Path):
    _, manager, transport, handler = _setup(tmp_path)
    manager.records = [
        {
            "id": "abcd1234efgh",
            "chat_id": "oc_1",
            "state": "running",
            "display_name": "demo · abcd",
            "started_at": time.time(),
        }
    ]
    handler(_payload(content=json.dumps({"text": "@_user_1 /stop"})))
    reply = transport.sent[0][1]
    assert "用法" in reply
    assert "abcd1234" in reply


def test_stop_without_id_and_no_running(tmp_path: Path):
    _, _, transport, handler = _setup(tmp_path)
    handler(_payload(content=json.dumps({"text": "@_user_1 /stop"})))
    assert "没有运行中的会话" in transport.sent[0][1]


def test_stop_unknown_session(tmp_path: Path):
    _, manager, transport, handler = _setup(tmp_path)
    manager.stop_error = "找不到会话：zzz"
    handler(_payload(content=json.dumps({"text": "@_user_1 /stop zzz"})))
    assert "停止失败" in transport.sent[0][1]


def test_unknown_command_replies_help(tmp_path: Path):
    _, _, transport, handler = _setup(tmp_path)
    handler(_payload(content=json.dumps({"text": "@_user_1 /deploy now"})))
    assert transport.cards
    assert "没有识别" in _card_text(transport.cards[0][1])


def test_plain_text_mention_replies_help(tmp_path: Path):
    _, _, transport, handler = _setup(tmp_path)
    handler(_payload(content=json.dumps({"text": "@_user_1 这个怎么用"})))
    assert transport.cards
    assert "没有识别" in _card_text(transport.cards[0][1])


def test_help_alias_without_slash(tmp_path: Path):
    _, _, transport, handler = _setup(tmp_path)
    handler(_payload(content=json.dumps({"text": "@_user_1 帮助"})))
    assert transport.cards
    assert "使用说明" in transport.cards[0][1]["header"]["title"]["content"]


def test_progress_status_reply(tmp_path: Path):
    progress = FakeProgress()
    _, _, transport, handler = _setup(tmp_path, progress=progress)
    handler(_payload(content=json.dumps({"text": "@_user_1 /progress"})))
    assert "进度模式" in transport.sent[0][1]
    assert progress.interactions == 1


def test_progress_sets_mode_and_persists(tmp_path: Path):
    progress = FakeProgress()
    _, _, transport, handler = _setup(tmp_path, progress=progress)
    handler(_payload(content=json.dumps({"text": "@_user_1 /progress off"})))
    assert progress.mode == "off"
    assert "已记忆" in transport.sent[0][1]


def test_progress_sets_style(tmp_path: Path):
    progress = FakeProgress()
    _, _, transport, handler = _setup(tmp_path, progress=progress)
    handler(
        _payload(content=json.dumps({"text": "@_user_1 /progress style detailed"}))
    )
    assert progress.style == "detailed"
    assert "已记忆" in transport.sent[0][1]


def test_progress_reset(tmp_path: Path):
    progress = FakeProgress()
    _, _, transport, handler = _setup(tmp_path, progress=progress)
    handler(_payload(content=json.dumps({"text": "@_user_1 /progress reset"})))
    assert progress.resets == 1
    assert "config 默认" in transport.sent[0][1]


def test_progress_invalid_argument_shows_usage(tmp_path: Path):
    progress = FakeProgress()
    _, _, transport, handler = _setup(tmp_path, progress=progress)
    handler(_payload(content=json.dumps({"text": "@_user_1 /progress loud"})))
    assert transport.cards
    assert "参数不正确" in _card_text(transport.cards[0][1])


def test_bot_added_sends_welcome_and_help(tmp_path: Path):
    project = tmp_path / "demo"
    project.mkdir()
    config = Config(
        "app",
        "secret",
        tmp_path,
        project_chats={str(project): "oc_1"},
        allowed_open_ids={"ou_ok"},
    )
    transport = FakeTransport()
    handler = make_bot_added_handler(config, transport)

    handler({"chat_id": "oc_1"})

    assert transport.sent and "demo" in transport.sent[0][1]
    assert transport.cards
    assert transport.cards[0][1]["header"]["title"]["content"] == "使用说明"


def test_bot_added_unconfigured_chat(tmp_path: Path):
    config = Config("app", "secret", tmp_path, allowed_open_ids={"ou_ok"})
    transport = FakeTransport()
    handler = make_bot_added_handler(config, transport)

    handler({"chat_id": "oc_other"})

    assert transport.cards
    assert transport.cards[0][1]["header"]["title"]["content"] == "需要配置"


def test_message_interaction_resets_progress_backoff(tmp_path: Path):
    progress = FakeProgress()
    _, _, _, handler = _setup(tmp_path, progress=progress)
    handler(_payload(content=json.dumps({"text": "@_user_1 /help"})))
    assert progress.interactions == 1
