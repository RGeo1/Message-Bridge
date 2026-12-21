import json
import time
from pathlib import Path

from bridge.config import Config
from bridge.idempotency import EventDeduper
from bridge.message_handler import make_bot_added_handler, make_message_handler
from bridge.setup import SetupState


class FakeTransport:
    def __init__(self):
        self.sent: list[tuple[str, str]] = []
        self.cards: list[tuple[str, dict]] = []
        self.chat_alive: dict[str, bool] = {}

    def send_text(self, chat_id: str, text: str) -> None:
        self.sent.append((chat_id, text))

    def send_card(self, chat_id: str, card: dict) -> str:
        self.cards.append((chat_id, card))
        return f"om_{len(self.cards)}"

    def chat_exists(self, chat_id: str) -> bool | None:
        return self.chat_alive.get(chat_id, True)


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
        self.resumed: list[str] = []
        self.records: list[dict] = []
        self.current_record: dict | None = None
        self.stopped: list[str] = []
        self.stop_error: str | None = None

    def current(self, chat_id: str) -> dict | None:
        return self.current_record

    def set_current(self, chat_id: str, session_id: str) -> dict | None:
        for item in self.records:
            if item.get("id") == session_id:
                self.current_record = item
                return item
        return None

    def stop(self, session_id: str) -> dict:
        if self.stop_error:
            raise ValueError(self.stop_error)
        self.stopped.append(session_id)
        return {
            "id": "abcd1234efgh",
            "display_name": "demo · abcd",
            "state": "stopped",
        }

    def submit(
        self,
        project: str,
        task: str,
        permission_mode: str = "default",
        resume: str | None = None,
    ) -> dict:
        self.submitted.append((project, task))
        if resume:
            self.resumed.append(resume)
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


def _setup(
    tmp_path: Path, progress=None, local_active=None, peer_deliver=None, broker=None
):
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
        config,
        manager,
        transport,
        deduper,
        progress=progress,
        local_active=local_active,
        peer_deliver=peer_deliver,
        broker=broker,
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
    assert "ou_other" in transport.sent[0][1]
    assert manager.submitted == []


def test_unconfigured_chat_gets_setup_card(tmp_path: Path):
    _, _, transport, handler = _setup(tmp_path)
    handler(_payload(chat_id="oc_other"))
    assert transport.cards
    assert transport.cards[0][1]["header"]["title"]["content"] == "初始化配置"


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


def test_run_blocks_when_local_session_active(tmp_path: Path):
    _, manager, transport, handler = _setup(
        tmp_path, local_active=lambda project: True
    )
    handler(_payload(content=json.dumps({"text": "@_user_1 /run 实现 X"})))
    assert manager.submitted == []
    reply = transport.sent[0][1]
    assert "独立的新会话" in reply
    assert "--force" in reply


def test_run_force_starts_new_session_when_local_active(tmp_path: Path):
    project, manager, transport, handler = _setup(
        tmp_path, local_active=lambda project: True
    )
    handler(_payload(content=json.dumps({"text": "@_user_1 /run --force 实现 X"})))
    assert manager.submitted == [(str(project), "实现 X")]
    assert "新会话" in transport.sent[0][1]


def test_run_force_prefix_requires_word_boundary(tmp_path: Path):
    _, manager, transport, handler = _setup(
        tmp_path, local_active=lambda project: True
    )
    handler(_payload(content=json.dumps({"text": "@_user_1 /run --forceful 任务"})))
    assert manager.submitted == []
    assert "--force" in transport.sent[0][1]


def test_say_delivers_to_local_session(tmp_path: Path):
    calls: list[tuple[str, str]] = []

    def deliver(project: str, text: str) -> str:
        calls.append((project, text))
        return "abcd1234"

    project, _, transport, handler = _setup(tmp_path, peer_deliver=deliver)
    handler(_payload(content=json.dumps({"text": "@_user_1 /say 继续执行"})))
    assert calls == [(str(project), "继续执行")]
    assert "已发送到本地会话" in transport.sent[0][1]


def test_say_reports_injection_failure(tmp_path: Path):
    from bridge.peer_session import PeerError

    def deliver(project: str, text: str) -> str:
        raise PeerError("该项目没有活跃的本地 Claude 会话")

    _, _, transport, handler = _setup(tmp_path, peer_deliver=deliver)
    handler(_payload(content=json.dumps({"text": "@_user_1 /say 继续"})))
    assert "注入失败" in transport.sent[0][1]
    assert "没有活跃" in transport.sent[0][1]


def test_say_single_session_delivers_directly(tmp_path: Path, monkeypatch):
    import bridge.message_handler as mh

    monkeypatch.setattr(
        mh.peer_session,
        "list_sessions",
        lambda project: [
            {"sessionId": "aaaa1111-0000", "name": "会话A", "status": "idle"}
        ],
    )
    monkeypatch.setattr(
        mh.peer_session, "deliver_to", lambda session, text: "会话A · aaaa1111"
    )
    _, _, transport, handler = _setup(tmp_path)
    handler(_payload(content=json.dumps({"text": "@_user_1 /say 继续"})))
    assert "已发送到本地会话" in transport.sent[0][1]
    assert "会话A" in transport.sent[0][1]


def test_say_busy_session_reports_queue(tmp_path: Path, monkeypatch):
    import bridge.message_handler as mh

    monkeypatch.setattr(
        mh.peer_session,
        "list_sessions",
        lambda project: [
            {"sessionId": "aaaa1111-0000", "name": "会话A", "status": "busy"}
        ],
    )
    monkeypatch.setattr(
        mh.peer_session, "deliver_to", lambda session, text: "会话A · aaaa1111"
    )
    _, _, transport, handler = _setup(tmp_path)
    handler(_payload(content=json.dumps({"text": "@_user_1 /say 继续"})))
    assert "正在执行" in transport.sent[0][1]
    assert "排队" in transport.sent[0][1]
    assert "/btw" in transport.sent[0][1]


def test_say_shell_session_reports_non_idle(tmp_path: Path, monkeypatch):
    import bridge.message_handler as mh

    monkeypatch.setattr(
        mh.peer_session,
        "list_sessions",
        lambda project: [
            {"pid": 42, "sessionId": "s", "name": "A", "status": "shell"}
        ],
    )
    monkeypatch.setattr(
        mh.peer_session, "deliver_to", lambda session, text: "A · s"
    )
    _, _, transport, handler = _setup(tmp_path)
    handler(_payload(content=json.dumps({"text": "@_user_1 /say 在吗"})))
    assert "不是空闲状态" in transport.sent[0][1]
    assert "正在执行当前任务" not in transport.sent[0][1]


def test_say_multiple_sessions_sends_choice_card(tmp_path: Path, monkeypatch):
    import bridge.message_handler as mh

    class FakeBroker:
        def create(self, kind, session_id, chat_id, payload, ttl_s):
            from types import SimpleNamespace

            assert kind == "say_target"
            assert payload["text"] == "现在什么情况"
            return SimpleNamespace(id="pid-say")

    monkeypatch.setattr(
        mh.peer_session,
        "list_sessions",
        lambda project: [
            {"sessionId": "aaaa1111-0000", "name": "会话A", "status": "idle"},
            {"sessionId": "bbbb2222-0000", "name": "会话B", "status": "busy"},
        ],
    )
    _, _, transport, handler = _setup(tmp_path, broker=FakeBroker())
    handler(_payload(content=json.dumps({"text": "@_user_1 /say 现在什么情况"})))
    assert transport.cards
    assert transport.cards[0][1]["header"]["title"]["content"] == "选择会话"
    assert "2 个本地会话" in transport.sent[0][1]


class _FakeTakeoverBroker:
    def create(self, kind, session_id, chat_id, payload, ttl_s):
        from types import SimpleNamespace

        assert kind == "takeover"
        assert payload["session_id"] == "sess-1"
        return SimpleNamespace(id="pid-takeover")


def test_takeover_idle_sends_card(tmp_path: Path, monkeypatch):
    import bridge.message_handler as mh

    monkeypatch.setattr(
        mh.peer_session,
        "list_sessions",
        lambda project: [
            {"pid": 42, "sessionId": "sess-1", "name": "会话A", "status": "idle"}
        ],
    )
    _, _, transport, handler = _setup(tmp_path, broker=_FakeTakeoverBroker())
    handler(_payload(content=json.dumps({"text": "@_user_1 /takeover 继续"})))
    assert transport.cards
    assert transport.cards[0][1]["header"]["title"]["content"] == "接管会话"
    assert "确认卡" in transport.sent[0][1]


def test_takeover_busy_session_refused(tmp_path: Path, monkeypatch):
    import bridge.message_handler as mh

    monkeypatch.setattr(
        mh.peer_session,
        "list_sessions",
        lambda project: [
            {"pid": 42, "sessionId": "sess-1", "name": "会话A", "status": "busy"}
        ],
    )
    _, _, transport, handler = _setup(tmp_path, broker=_FakeTakeoverBroker())
    handler(_payload(content=json.dumps({"text": "@_user_1 /takeover 继续"})))
    assert "不能接管" in transport.sent[0][1]


def test_takeover_multiple_sessions_requires_pid(tmp_path: Path, monkeypatch):
    import bridge.message_handler as mh

    monkeypatch.setattr(
        mh.peer_session,
        "list_sessions",
        lambda project: [
            {"pid": 1, "sessionId": "a", "name": "A", "status": "idle"},
            {"pid": 2, "sessionId": "b", "name": "B", "status": "idle"},
        ],
    )
    _, _, transport, handler = _setup(tmp_path, broker=_FakeTakeoverBroker())
    handler(_payload(content=json.dumps({"text": "@_user_1 /takeover 继续"})))
    assert "--pid" in transport.sent[0][1]


def test_continue_resumes_current_session_without_id(tmp_path: Path):
    project, manager, transport, handler = _setup(tmp_path)
    manager.current_record = {
        "id": "abcd1234efgh",
        "chat_id": "oc_1",
        "state": "done",
        "session_id": "sess-9",
        "project": str(project),
        "display_name": "demo · abcd",
    }
    handler(_payload(content=json.dumps({"text": "@_user_1 /continue 继续任务"})))
    assert manager.submitted == [(str(project), "继续任务")]
    assert manager.resumed == ["sess-9"]
    assert "已继续当前会话" in transport.sent[0][1]


def test_continue_without_current_session_guides(tmp_path: Path):
    _, manager, transport, handler = _setup(tmp_path)
    handler(_payload(content=json.dumps({"text": "@_user_1 /continue 继续任务"})))
    assert manager.submitted == []
    assert "/run" in transport.sent[0][1] and "/takeover" in transport.sent[0][1]


def test_switch_changes_current_and_continue_uses_it(tmp_path: Path):
    project, manager, transport, handler = _setup(tmp_path)
    manager.records = [
        {
            "id": "aaaa1111bbbb",
            "chat_id": "oc_1",
            "state": "done",
            "session_id": "sess-a",
            "project": str(project),
        },
        {
            "id": "cccc2222dddd",
            "chat_id": "oc_1",
            "state": "done",
            "session_id": "sess-c",
            "project": str(project),
        },
    ]
    handler(_payload(content=json.dumps({"text": "@_user_1 /switch 2"})))
    assert manager.current_record is not None
    assert manager.current_record["id"] == "cccc2222dddd"

    handler(
        _payload(
            message_id="om_switch_continue",
            event_id="ev_switch_continue",
            content=json.dumps({"text": "@_user_1 /continue 继续任务"}),
        )
    )
    assert manager.resumed == ["sess-c"]


def test_stop_defaults_to_current_running_session(tmp_path: Path):
    _, manager, transport, handler = _setup(tmp_path)
    manager.current_record = {
        "id": "abcd1234efgh",
        "chat_id": "oc_1",
        "state": "running",
        "session_id": "sess-9",
        "display_name": "demo · abcd",
    }
    handler(_payload(content=json.dumps({"text": "@_user_1 /stop"})))
    assert manager.stopped == ["abcd1234efgh"]
    assert "已停止" in transport.sent[0][1]


def test_sessions_listing_is_numbered_and_marks_current(tmp_path: Path):
    _, manager, transport, handler = _setup(tmp_path)
    record = {
        "id": "abcd1234efgh",
        "chat_id": "oc_1",
        "state": "done",
        "started_at": time.time(),
        "display_name": "demo · abcd",
    }
    manager.records = [record]
    manager.current_record = record
    handler(_payload(content=json.dumps({"text": "@_user_1 /sessions"})))
    text = transport.sent[0][1]
    assert "★1. abcd1234" in text
    assert "本地会话：" in text


def test_continue_refuses_running_session(tmp_path: Path):
    project, manager, transport, handler = _setup(tmp_path)
    manager.current_record = {
        "id": "abcd1234efgh",
        "chat_id": "oc_1",
        "state": "running",
        "session_id": "sess-9",
        "project": str(project),
    }
    handler(_payload(content=json.dumps({"text": "@_user_1 /continue 继续任务"})))
    assert manager.submitted == []
    assert "仍在执行" in transport.sent[0][1]


def test_continue_without_task_shows_usage(tmp_path: Path):
    _, manager, transport, handler = _setup(tmp_path)
    handler(_payload(content=json.dumps({"text": "@_user_1 /continue"})))
    assert "用法" in transport.sent[0][1]
    assert manager.submitted == []


def test_say_without_text_shows_usage(tmp_path: Path):
    _, _, transport, handler = _setup(tmp_path)
    handler(_payload(content=json.dumps({"text": "@_user_1 /say"})))
    assert "用法" in transport.sent[0][1]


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
    assert "托管会话：暂无" in transport.sent[0][1]
    assert "本地会话：无活跃进程" in transport.sent[0][1]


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

    handler({"chat_id": "oc_1", "operator_open_id": "ou_ok"})

    assert transport.sent and "demo" in transport.sent[0][1]
    assert transport.cards
    assert transport.cards[0][1]["header"]["title"]["content"] == "使用说明"


def test_bot_added_unconfigured_chat_sends_setup_card(tmp_path: Path):
    config = Config("app", "secret", tmp_path, allowed_open_ids={"ou_ok"})
    transport = FakeTransport()
    handler = make_bot_added_handler(config, transport)

    handler({"chat_id": "oc_other", "operator_open_id": "ou_ok"})

    assert transport.cards
    assert transport.cards[0][1]["header"]["title"]["content"] == "初始化配置"


def test_bot_added_non_whitelisted_operator(tmp_path: Path):
    config = Config("app", "secret", tmp_path, allowed_open_ids={"ou_ok"})
    transport = FakeTransport()
    handler = make_bot_added_handler(config, transport)

    handler({"chat_id": "oc_other", "operator_open_id": "ou_other"})

    assert transport.cards
    assert transport.cards[0][1]["header"]["title"]["content"] == "无权限初始化"


def _unbound_setup(tmp_path: Path):
    project = tmp_path / "target"
    project.mkdir()
    config = Config(
        "app",
        "secret",
        tmp_path,
        project_chats={},
        allowed_open_ids={"ou_ok"},
        bindings_path=tmp_path / "bindings.json",
    )
    manager = FakeManager()
    transport = FakeTransport()
    handler = make_message_handler(
        config, manager, transport, EventDeduper(tmp_path / "dedupe.json")
    )
    return project, config, transport, handler


def test_unconfigured_group_path_message_binds(tmp_path: Path):
    project, config, transport, handler = _unbound_setup(tmp_path)

    handler(_payload(content=json.dumps({"text": f"@_user_1 {project}"})))

    assert config.project_for_chat("oc_1")
    assert transport.cards
    assert transport.cards[-1][1]["header"]["title"]["content"] == "初始化完成"


def test_unconfigured_group_plain_text_shows_setup_card(tmp_path: Path):
    _, _, transport, handler = _unbound_setup(tmp_path)

    handler(_payload(content=json.dumps({"text": "@_user_1 你好"})))

    assert transport.cards
    assert transport.cards[0][1]["header"]["title"]["content"] == "初始化配置"


def test_unconfigured_group_invalid_path_shows_error(tmp_path: Path):
    _, config, transport, handler = _unbound_setup(tmp_path)
    missing = tmp_path / "missing"

    handler(_payload(content=json.dumps({"text": f"@_user_1 {missing}"})))

    assert config.project_for_chat("oc_1") is None
    assert transport.cards
    assert "不存在" in _card_text(transport.cards[0][1])


def test_setup_bootstraps_first_operator_and_binds(tmp_path: Path):
    project = tmp_path / "target"
    project.mkdir()
    config = Config(
        "app",
        "secret",
        tmp_path,
        project_chats={},
        allowed_open_ids=set(),
        bindings_path=tmp_path / "bindings.json",
        operators_path=tmp_path / "operators.json",
    )
    setup = SetupState(tmp_path / "setup-state.json")
    setup.start(ttl_s=60)
    transport = FakeTransport()
    handler = make_message_handler(
        config,
        FakeManager(),
        transport,
        EventDeduper(tmp_path / "dedupe.json"),
        setup=setup,
    )

    handler(
        _payload(
            sender_open_id="ou_first",
            content=json.dumps({"text": f"@_user_1 {project}"}),
        )
    )

    assert "ou_first" in config.allowed_open_ids
    assert config.project_for_chat("oc_1") == str(project.resolve())
    assert not setup.is_active()
    assert any("加入白名单" in text for _, text in transport.sent)


def test_setup_completes_for_existing_operator(tmp_path: Path):
    project = tmp_path / "target"
    project.mkdir()
    config = Config(
        "app",
        "secret",
        tmp_path,
        project_chats={},
        allowed_open_ids={"ou_ok"},
        bindings_path=tmp_path / "bindings.json",
    )
    setup = SetupState(tmp_path / "setup-state.json")
    setup.start(ttl_s=60)
    handler = make_message_handler(
        config,
        FakeManager(),
        FakeTransport(),
        EventDeduper(tmp_path / "dedupe.json"),
        setup=setup,
    )

    handler(
        _payload(
            sender_open_id="ou_ok",
            content=json.dumps({"text": f"@_user_1 {project}"}),
        )
    )

    assert config.project_for_chat("oc_1") == str(project.resolve())
    assert not setup.is_active()


def test_setup_rejects_second_operator(tmp_path: Path):
    config = Config(
        "app",
        "secret",
        tmp_path,
        project_chats={},
        allowed_open_ids=set(),
        bindings_path=tmp_path / "bindings.json",
        operators_path=tmp_path / "operators.json",
    )
    setup = SetupState(tmp_path / "setup-state.json")
    setup.start(ttl_s=60)
    transport = FakeTransport()
    handler = make_message_handler(
        config,
        FakeManager(),
        transport,
        EventDeduper(tmp_path / "dedupe.json"),
        setup=setup,
    )

    handler(
        _payload(
            sender_open_id="ou_first",
            message_id="om_first",
            content=json.dumps({"text": "@_user_1 你好"}),
        )
    )
    handler(
        _payload(
            sender_open_id="ou_second",
            message_id="om_second",
            content=json.dumps({"text": "@_user_1 你好"}),
        )
    )

    assert "ou_first" in config.allowed_open_ids
    assert "ou_second" not in config.allowed_open_ids
    assert any("无权限" in text for _, text in transport.sent)


def test_bot_added_bootstraps_operator(tmp_path: Path):
    config = Config(
        "app",
        "secret",
        tmp_path,
        project_chats={},
        allowed_open_ids=set(),
        operators_path=tmp_path / "operators.json",
    )
    setup = SetupState(tmp_path / "setup-state.json")
    setup.start(ttl_s=60)
    transport = FakeTransport()
    handler = make_bot_added_handler(config, transport, setup=setup)

    handler({"chat_id": "oc_1", "operator_open_id": "ou_first"})

    assert "ou_first" in config.allowed_open_ids
    assert transport.cards
    assert transport.cards[0][1]["header"]["title"]["content"] == "初始化配置"


def test_bind_reuses_project_when_old_chat_is_gone(tmp_path: Path):
    project = tmp_path / "target"
    project.mkdir()
    config = Config(
        "app",
        "secret",
        tmp_path,
        project_chats={str(project): "oc_old"},
        allowed_open_ids={"ou_ok"},
        bindings_path=tmp_path / "bindings.json",
    )
    transport = FakeTransport()
    transport.chat_alive["oc_old"] = False
    handler = make_message_handler(
        config,
        FakeManager(),
        transport,
        EventDeduper(tmp_path / "dedupe.json"),
    )

    handler(
        _payload(
            chat_id="oc_new",
            content=json.dumps({"text": f"@_user_1 {project}"}),
        )
    )

    assert config.project_for_chat("oc_new") == str(project.resolve())
    assert config.project_for_chat("oc_old") is None
    assert transport.cards[-1][1]["header"]["title"]["content"] == "初始化完成"


def test_rebind_from_group(tmp_path: Path):
    project, config, transport, handler = _unbound_setup(tmp_path)
    handler(_payload(content=json.dumps({"text": f"@_user_1 {project}"})))
    second = tmp_path / "second"
    second.mkdir()

    handler(
        _payload(
            content=json.dumps({"text": f"@_user_1 /rebind {second}"}),
            message_id="om_rebind",
        )
    )

    assert config.project_for_chat("oc_1") == str(second.resolve())
    assert transport.cards[-1][1]["header"]["title"]["content"] == "初始化完成"


def test_message_interaction_resets_progress_backoff(tmp_path: Path):
    progress = FakeProgress()
    _, _, _, handler = _setup(tmp_path, progress=progress)
    handler(_payload(content=json.dumps({"text": "@_user_1 /help"})))
    assert progress.interactions == 1
