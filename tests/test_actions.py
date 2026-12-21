import json
from pathlib import Path

import bridge.main as main_module
from bridge.claude_host import _tool_text
from bridge.config import Config
from bridge.idempotency import EventDeduper
from bridge.main import make_action_handler
from bridge.sessions import PendingBroker, PendingStore
from bridge.setup import SetupState


def _walk(elements):
    for element in elements or []:
        yield element
        if element.get("tag") == "form":
            yield from _walk(element.get("elements"))
        for column in element.get("columns") or []:
            yield from _walk(column.get("elements"))


def _card_text(card: dict) -> str:
    parts: list[str] = []
    for element in _walk((card.get("body") or {}).get("elements")):
        if element.get("tag") == "markdown":
            parts.append(str(element.get("content") or ""))
        for field in element.get("fields") or []:
            text = field.get("text") or {}
            parts.append(str(text.get("content") or ""))
        if element.get("tag") == "button":
            parts.append(str((element.get("text") or {}).get("content") or ""))
        if element.get("tag") in {"input", "select_static", "multi_select_static"}:
            parts.append(str((element.get("placeholder") or {}).get("content") or ""))
    return "\n".join(part for part in parts if part)


class FakeManager:
    def __init__(self):
        self.stopped: list[str] = []
        self.error: str | None = None

    def stop(self, session_id: str) -> dict:
        if self.error:
            raise ValueError(self.error)
        self.stopped.append(session_id)
        return {
            "id": "abcd1234efgh",
            "display_name": "demo · abcd",
            "state": "stopped",
        }


def _config(tmp_path: Path) -> Config:
    return Config(
        app_id="cli_test",
        app_secret="secret",
        state_dir=tmp_path,
        allowed_open_ids={"ou_ok"},
    )


def test_whitelist_rejects_unknown_operator(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create("question", "s1", "c1", {"project": "demo"}, ttl_s=60)
    handler = make_action_handler(
        _config(tmp_path),
        PendingBroker(store),
        store,
        EventDeduper(tmp_path / "dedupe.json"),
    )

    result = handler(
        {"pending_id": pending.id, "choice": "option:0"},
        "ou_other",
        "event-1",
        "chat",
        "msg",
    )

    assert result["ok"] is False
    assert store.get(pending.id).status == "open"


def test_setup_form_bootstraps_operator(tmp_path: Path):
    project = tmp_path / "demo"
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
    store = PendingStore(tmp_path / "pending.json")
    handler = make_action_handler(
        config,
        PendingBroker(store),
        store,
        EventDeduper(tmp_path / "dedupe.json"),
        setup=setup,
    )

    result = handler(
        {},
        "ou_first",
        "event-1",
        "oc_1",
        "msg",
        {"form_value": {"project_dir": str(project)}},
    )

    assert result["ok"] is True
    assert "ou_first" in config.allowed_open_ids
    assert config.project_for_chat("oc_1") == str(project.resolve())
    assert not setup.is_active()


def test_setup_form_binds_project(tmp_path: Path):
    project = tmp_path / "demo"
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
    store = PendingStore(tmp_path / "pending.json")
    handler = make_action_handler(
        config,
        PendingBroker(store),
        store,
        EventDeduper(tmp_path / "dedupe.json"),
        setup=setup,
    )

    result = handler(
        {},
        "ou_ok",
        "event-1",
        "oc_1",
        "msg",
        {"form_value": {"project_dir": str(project)}},
    )

    assert result["ok"] is True
    assert result["update"]["header"]["title"]["content"] == "初始化完成"
    assert config.project_for_chat("oc_1") == str(project.resolve())
    assert not setup.is_active()


def test_enable_remote_installs_hooks_and_switches_mode(tmp_path: Path, monkeypatch):
    project = tmp_path / "demo"
    project.mkdir()
    config = Config(
        "app",
        "secret",
        tmp_path,
        project_chats={},
        allowed_open_ids={"ou_ok"},
        bindings_path=tmp_path / "bindings.json",
    )
    bound = config.bind_project("oc_1", str(project))
    store = PendingStore(tmp_path / "pending.json")
    calls: dict[str, object] = {}
    monkeypatch.setattr(
        main_module, "install_hooks", lambda path: calls.setdefault("install", path)
    )
    monkeypatch.setattr(
        main_module, "save_mode", lambda state, mode: calls.setdefault("mode", mode)
    )
    monkeypatch.setattr(main_module, "apply_hook_mode", lambda state, mode: None)
    monkeypatch.setattr(main_module, "ensure_serve", lambda cfg: True)
    handler = make_action_handler(
        config, PendingBroker(store), store, EventDeduper(tmp_path / "dedupe.json")
    )

    result = handler(
        {"action": "enable_remote", "project": bound, "choice": "yes"},
        "ou_ok",
        "event-2",
        "oc_1",
        "msg2",
        {},
    )

    assert result["ok"] is True
    assert calls["mode"] == "remote"
    assert str(calls["install"]).lower().endswith("demo")


def test_enable_remote_later_keeps_mode(tmp_path: Path, monkeypatch):
    project = tmp_path / "demo"
    project.mkdir()
    config = Config(
        "app",
        "secret",
        tmp_path,
        project_chats={},
        allowed_open_ids={"ou_ok"},
        bindings_path=tmp_path / "bindings.json",
    )
    bound = config.bind_project("oc_1", str(project))
    store = PendingStore(tmp_path / "pending.json")
    monkeypatch.setattr(
        main_module,
        "install_hooks",
        lambda path: (_ for _ in ()).throw(AssertionError("must not install")),
    )
    handler = make_action_handler(
        config, PendingBroker(store), store, EventDeduper(tmp_path / "dedupe.json")
    )

    result = handler(
        {"action": "enable_remote", "project": bound, "choice": "no"},
        "ou_ok",
        "event-3",
        "oc_1",
        "msg3",
        {},
    )

    assert result["ok"] is True
    assert result["toast"]["type"] == "info"


def test_say_target_delivers_to_chosen_session(tmp_path: Path, monkeypatch):
    project = tmp_path / "demo"
    project.mkdir()
    config = Config(
        "app",
        "secret",
        tmp_path,
        project_chats={},
        allowed_open_ids={"ou_ok"},
        bindings_path=tmp_path / "bindings.json",
    )
    bound = config.bind_project("oc_1", str(project))
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "say_target",
        "say",
        "oc_1",
        {"text": "继续", "project": bound, "candidates": [{"key": "pid:1"}]},
        60,
    )
    monkeypatch.setattr(
        main_module.peer_session,
        "list_sessions",
        lambda project: [
            {"pid": 1, "sessionId": "k1", "name": "会话A", "status": "idle"}
        ],
    )
    monkeypatch.setattr(
        main_module.peer_session, "deliver_to", lambda session, text: "会话A · k1"
    )
    handler = make_action_handler(
        config, PendingBroker(store), store, EventDeduper(tmp_path / "dedupe.json")
    )

    result = handler(
        {"pending_id": pending.id, "choice": "say:pid:1"},
        "ou_ok",
        "ev-say",
        "oc_1",
        "msg",
        {},
    )

    assert result["ok"] is True
    assert "已发送" in result["toast"]["content"]


def test_takeover_confirm_resumes_same_session(tmp_path: Path, monkeypatch):
    project = tmp_path / "demo"
    project.mkdir()
    config = Config(
        "app",
        "secret",
        tmp_path,
        project_chats={},
        allowed_open_ids={"ou_ok"},
        bindings_path=tmp_path / "bindings.json",
    )
    bound = config.bind_project("oc_1", str(project))
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "takeover",
        "takeover",
        "oc_1",
        {
            "task": "继续",
            "project": bound,
            "pid": 42,
            "session_id": "sess-1",
            "label": "会话A · pid42",
        },
        60,
    )

    class FakeManager:
        def __init__(self):
            self.calls = []

        def submit(self, project, task, permission_mode="default", resume=None):
            self.calls.append((project, task, resume))
            return {"id": "abcd1234"}

    manager = FakeManager()
    calls: dict[str, object] = {}
    monkeypatch.setattr(
        main_module.peer_session,
        "list_sessions",
        lambda project: [
            {"pid": 42, "sessionId": "sess-1", "name": "会话A", "status": "idle"}
        ],
    )
    monkeypatch.setattr(
        main_module.peer_session,
        "terminate",
        lambda pid, timeout_s=10.0: calls.setdefault("pid", pid) or True,
    )
    handler = make_action_handler(
        config,
        PendingBroker(store),
        store,
        EventDeduper(tmp_path / "dedupe.json"),
        manager_holder={"manager": manager},
    )

    result = handler(
        {"pending_id": pending.id, "choice": "confirm"},
        "ou_ok",
        "ev-takeover",
        "oc_1",
        "msg",
        {},
    )

    assert result["ok"] is True
    assert calls["pid"] == 42
    assert manager.calls == [(bound, "继续", "sess-1")]


def test_takeover_validates_before_killing(tmp_path: Path, monkeypatch):
    project = tmp_path / "demo"
    project.mkdir()
    config = Config(
        "app",
        "secret",
        tmp_path,
        project_chats={},
        allowed_open_ids={"ou_ok"},
        bindings_path=tmp_path / "bindings.json",
    )
    bound = config.bind_project("oc_1", str(project))
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "takeover",
        "takeover",
        "oc_1",
        {
            "task": "继续",
            "project": bound,
            "pid": 42,
            "session_id": "sess-1",
            "label": "会话A",
        },
        60,
    )
    calls: list[int] = []
    monkeypatch.setattr(
        main_module.peer_session,
        "list_sessions",
        lambda p: [
            {"pid": 42, "sessionId": "sess-1", "name": "A", "status": "idle"}
        ],
    )
    monkeypatch.setattr(
        main_module.peer_session,
        "terminate",
        lambda pid, timeout_s=10.0: calls.append(pid) or True,
    )
    handler = make_action_handler(
        config,
        PendingBroker(store),
        store,
        EventDeduper(tmp_path / "dedupe.json"),
        manager_holder={},
    )
    result = handler(
        {"pending_id": pending.id, "choice": "confirm"},
        "ou_ok",
        "ev-takeover-2",
        "oc_1",
        "msg",
        {},
    )
    assert result["ok"] is False
    assert calls == []


def test_setup_form_reports_invalid_path(tmp_path: Path):
    config = Config(
        "app",
        "secret",
        tmp_path,
        project_chats={},
        allowed_open_ids={"ou_ok"},
        bindings_path=tmp_path / "bindings.json",
    )
    store = PendingStore(tmp_path / "pending.json")
    handler = make_action_handler(
        config,
        PendingBroker(store),
        store,
        EventDeduper(tmp_path / "dedupe.json"),
    )

    result = handler(
        {},
        "ou_ok",
        "event-1",
        "oc_1",
        "msg",
        {"form_value": {"project_dir": str(tmp_path / "missing")}},
    )

    assert result["ok"] is False
    assert "不存在" in _card_text(result["update"])


def test_setup_form_rejects_non_whitelisted_operator(tmp_path: Path):
    config = Config(
        "app",
        "secret",
        tmp_path,
        project_chats={},
        allowed_open_ids={"ou_ok"},
        bindings_path=tmp_path / "bindings.json",
    )
    store = PendingStore(tmp_path / "pending.json")
    handler = make_action_handler(
        config,
        PendingBroker(store),
        store,
        EventDeduper(tmp_path / "dedupe.json"),
    )
    project = tmp_path / "demo"
    project.mkdir()

    result = handler(
        {},
        "ou_other",
        "event-1",
        "oc_1",
        "msg",
        {"form_value": {"project_dir": str(project)}},
    )

    assert result["ok"] is False
    assert config.project_for_chat("oc_1") is None


def test_stop_button_calls_manager(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    manager = FakeManager()
    handler = make_action_handler(
        _config(tmp_path),
        PendingBroker(store),
        store,
        EventDeduper(tmp_path / "dedupe.json"),
        manager_holder={"manager": manager},
    )

    result = handler(
        {"action": "stop_session", "session_id": "abcd1234"},
        "ou_ok",
        "event-1",
        "chat",
        "msg",
    )

    assert result["ok"] is True
    assert manager.stopped == ["abcd1234"]


def test_stop_button_rejects_unknown_operator(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    manager = FakeManager()
    handler = make_action_handler(
        _config(tmp_path),
        PendingBroker(store),
        store,
        EventDeduper(tmp_path / "dedupe.json"),
        manager_holder={"manager": manager},
    )

    result = handler(
        {"action": "stop_session", "session_id": "abcd1234"},
        "ou_other",
        "event-1",
        "chat",
        "msg",
    )

    assert result["ok"] is False
    assert manager.stopped == []


def test_stop_button_without_manager(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    handler = make_action_handler(
        _config(tmp_path),
        PendingBroker(store),
        store,
        EventDeduper(tmp_path / "dedupe.json"),
    )

    result = handler(
        {"action": "stop_session", "session_id": "abcd1234"},
        "ou_ok",
        "event-1",
        "chat",
        "msg",
    )

    assert result["ok"] is False
    assert "停止不可用" in result["toast"]["content"]


def test_stop_button_reports_manager_error(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    manager = FakeManager()
    manager.error = "找不到会话：zzz"
    handler = make_action_handler(
        _config(tmp_path),
        PendingBroker(store),
        store,
        EventDeduper(tmp_path / "dedupe.json"),
        manager_holder={"manager": manager},
    )

    result = handler(
        {"action": "stop_session", "session_id": "zzz"},
        "ou_ok",
        "event-1",
        "chat",
        "msg",
    )

    assert result["ok"] is False
    assert "停止失败" in result["toast"]["content"]


def test_form_submit_without_value_resolves_by_message_id(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create("text", "s1", "c1", {"project": "demo"}, ttl_s=60)
    store.set_message(pending.id, "om_card")
    handler = make_action_handler(
        _config(tmp_path),
        PendingBroker(store),
        store,
        EventDeduper(tmp_path / "dedupe.json"),
    )

    result = handler(
        {},
        "ou_ok",
        "event-1",
        "c1",
        "om_card",
        {"form_value": {"answer": "hello"}},
    )

    assert result["ok"] is True
    assert store.get(pending.id).answer == "text:hello"


def test_single_text_form_without_value_uses_choice_field(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "single_text",
        "s1",
        "c1",
        {"project": "demo", "options": ["A", "B"], "selected": None},
        ttl_s=60,
    )
    store.set_message(pending.id, "om_card2")
    handler = make_action_handler(
        _config(tmp_path),
        PendingBroker(store),
        store,
        EventDeduper(tmp_path / "dedupe.json"),
    )

    result = handler(
        {},
        "ou_ok",
        "event-2",
        "c1",
        "om_card2",
        {"form_value": {"choice_0": "1", "answer_0": ""}},
    )

    assert result["ok"] is True
    assert store.get(pending.id).answer == 'single_text:{"selected": 1, "text": ""}'


def test_first_click_resolves_and_returns_updated_card(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "question",
        "s1",
        "c1",
        {"project": "demo", "options": ["继续", "取消"]},
        ttl_s=60,
    )
    handler = make_action_handler(
        _config(tmp_path),
        PendingBroker(store),
        store,
        EventDeduper(tmp_path / "dedupe.json"),
    )

    result = handler(
        {"pending_id": pending.id, "choice": "option:0"},
        "ou_ok",
        "event-1",
        "chat",
        "msg",
    )

    assert result["ok"] is True
    assert result["update"]["header"]["title"]["content"].startswith("已回答")
    assert store.get(pending.id).status == "claimed"


def test_duplicate_event_still_refreshes_the_card(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create("question", "s1", "c1", {"project": "demo"}, ttl_s=60)
    store.claim(pending.id, "option:0", "ou_ok")
    deduper = EventDeduper(tmp_path / "dedupe.json")
    deduper.check_and_add("event-1")
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, deduper
    )

    result = handler(
        {"pending_id": pending.id, "choice": "option:0"},
        "ou_ok",
        "event-1",
        "chat",
        "msg",
    )

    assert result["ok"] is True
    assert result["update"]["header"]["title"]["content"].startswith("已回答")


def test_expired_pending_click_returns_expired_card(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create("question", "s1", "c1", {"project": "demo"}, ttl_s=60)
    store.expire_if_open(pending.id)
    handler = make_action_handler(
        _config(tmp_path),
        PendingBroker(store),
        store,
        EventDeduper(tmp_path / "dedupe.json"),
    )

    result = handler(
        {"pending_id": pending.id, "choice": "option:0"},
        "ou_ok",
        "event-1",
        "chat",
        "msg",
    )

    assert result["ok"] is True
    assert "已过期" in _card_text(result["update"])


def test_multi_toggle_then_submit(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "multi",
        "s1",
        "c1",
        {"project": "demo", "question": "pick", "options": ["A", "B"], "selected": []},
        ttl_s=60,
    )
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    toggled = handler(
        {"pending_id": pending.id, "choice": "toggle:0"}, "ou_ok", "e1", "c", "m"
    )
    assert toggled["ok"] is True
    assert store.get(pending.id).status == "open"
    assert store.get(pending.id).payload["selected"] == [0]

    submitted = handler(
        {"pending_id": pending.id, "choice": "submit"}, "ou_ok", "e2", "c", "m"
    )
    assert submitted["ok"] is True
    assert store.get(pending.id).status == "claimed"
    assert "A" in _card_text(submitted["update"])


def test_multi_submit_without_selection_is_rejected(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "multi",
        "s1",
        "c1",
        {"project": "demo", "question": "pick", "options": ["A"], "selected": []},
        ttl_s=60,
    )
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    result = handler(
        {"pending_id": pending.id, "choice": "submit"}, "ou_ok", "e1", "c", "m"
    )

    assert result["ok"] is False
    assert store.get(pending.id).status == "open"
    assert "至少选择一个" in _card_text(result["update"])


def test_text_submit_uses_form_value(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "text",
        "s1",
        "c1",
        {"project": "demo", "question": "type"},
        ttl_s=60,
    )
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    result = handler(
        {"pending_id": pending.id, "choice": "submit_text"},
        "ou_ok",
        "e1",
        "c",
        "m",
        {"form_value": {"answer": "请加日志"}, "value": {}},
    )

    assert result["ok"] is True
    assert store.get(pending.id).status == "claimed"
    assert "请加日志" in _card_text(result["update"])


def test_empty_text_is_rejected(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "text", "s1", "c1", {"project": "demo", "question": "type"}, ttl_s=60
    )
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    result = handler(
        {"pending_id": pending.id, "choice": "submit_text"},
        "ou_ok",
        "e1",
        "c",
        "m",
        {"form_value": {"answer": "   "}, "value": {}},
    )

    assert result["ok"] is False
    assert store.get(pending.id).status == "open"
    assert "请输入内容" in _card_text(result["update"])


def test_single_text_pick_then_submit_combines(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "single_text",
        "s1",
        "c1",
        {"project": "demo", "question": "q", "options": ["A", "B"], "selected": None},
        ttl_s=60,
    )
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    picked = handler(
        {"pending_id": pending.id, "choice": "pick:1"}, "ou_ok", "e1", "c", "m"
    )
    assert picked["ok"] is True
    assert store.get(pending.id).status == "open"
    assert store.get(pending.id).payload["selected"] == 1

    result = handler(
        {"pending_id": pending.id, "choice": "submit"},
        "ou_ok",
        "e2",
        "c",
        "m",
        {"form_value": {"answer": "补充说明"}, "value": {}},
    )
    assert result["ok"] is True
    assert store.get(pending.id).status == "claimed"
    answer = json.loads(store.get(pending.id).answer.split(":", 1)[1])
    assert answer["selected"] is None
    assert answer["text"] == "补充说明"
    content = _card_text(result["update"])
    assert "补充说明" in content


def test_single_text_submit_uses_text_only(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "single_text",
        "s1",
        "c1",
        {"project": "demo", "question": "q", "options": ["A"], "selected": None},
        ttl_s=60,
    )
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    result = handler(
        {"pending_id": pending.id, "choice": "submit"},
        "ou_ok",
        "e1",
        "c",
        "m",
        {"form_value": {"answer": "自定义说明"}, "value": {}},
    )

    assert result["ok"] is True
    assert store.get(pending.id).status == "claimed"
    assert "自定义说明" in _card_text(result["update"])


def test_single_text_empty_submit_is_rejected(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "single_text",
        "s1",
        "c1",
        {"project": "demo", "question": "q", "options": ["A"], "selected": None},
        ttl_s=60,
    )
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    result = handler(
        {"pending_id": pending.id, "choice": "submit"}, "ou_ok", "e1", "c", "m"
    )

    assert result["ok"] is False
    assert store.get(pending.id).status == "open"
    assert "请选择一个选项或输入内容" in _card_text(result["update"])


def test_multi_text_submit_combines_selection_and_text(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "multi_text",
        "s1",
        "c1",
        {"project": "demo", "question": "q", "options": ["A", "B"], "selected": []},
        ttl_s=60,
    )
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    handler({"pending_id": pending.id, "choice": "toggle:0"}, "ou_ok", "e1", "c", "m")
    result = handler(
        {"pending_id": pending.id, "choice": "submit"},
        "ou_ok",
        "e2",
        "c",
        "m",
        {"form_value": {"answer": "补充说明"}, "value": {}},
    )

    assert result["ok"] is True
    assert store.get(pending.id).status == "claimed"
    answer = json.loads(store.get(pending.id).answer.split(":", 1)[1])
    assert answer["selected"] == []
    assert answer["text"] == "补充说明"
    content = _card_text(result["update"])
    assert "补充说明" in content


def test_multi_text_empty_submit_is_rejected(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "multi_text",
        "s1",
        "c1",
        {"project": "demo", "question": "q", "options": ["A"], "selected": []},
        ttl_s=60,
    )
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    result = handler(
        {"pending_id": pending.id, "choice": "submit"}, "ou_ok", "e1", "c", "m"
    )

    assert result["ok"] is False
    assert store.get(pending.id).status == "open"
    assert "至少选择一个或输入内容" in _card_text(result["update"])


def _multi_question_pending(store: PendingStore):
    return store.create(
        "multi_question",
        "s1",
        "c1",
        {
            "project": "demo",
            "questions": [
                {
                    "question": "方案？",
                    "options": ["A", "B"],
                    "multi_select": False,
                    "selected": None,
                },
                {
                    "question": "模块？",
                    "options": ["X", "Y"],
                    "multi_select": True,
                    "selected": [],
                },
            ],
        },
        ttl_s=60,
    )


def test_multi_question_pick_toggle_then_submit(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = _multi_question_pending(store)
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    picked = handler(
        {"pending_id": pending.id, "choice": "pick:0:1"}, "ou_ok", "e1", "c", "m"
    )
    assert picked["ok"] is True
    assert store.get(pending.id).status == "open"
    assert store.get(pending.id).payload["questions"][0]["selected"] == 1

    handler({"pending_id": pending.id, "choice": "toggle:1:0"}, "ou_ok", "e2", "c", "m")
    handler({"pending_id": pending.id, "choice": "toggle:1:1"}, "ou_ok", "e3", "c", "m")
    assert store.get(pending.id).payload["questions"][1]["selected"] == [0, 1]

    submitted = handler(
        {"pending_id": pending.id, "choice": "submit"}, "ou_ok", "e4", "c", "m"
    )
    assert submitted["ok"] is True
    assert store.get(pending.id).status == "claimed"
    content = _card_text(submitted["update"])
    assert "B" in content and "X" in content and "Y" in content


def test_multi_question_submit_requires_all_answers(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = _multi_question_pending(store)
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    result = handler(
        {"pending_id": pending.id, "choice": "submit"}, "ou_ok", "e1", "c", "m"
    )

    assert result["ok"] is False
    assert store.get(pending.id).status == "open"
    assert "请回答所有问题" in _card_text(result["update"])


def _multi_question_free_text_pending(store: PendingStore):
    return store.create(
        "multi_question",
        "s1",
        "c1",
        {
            "project": "demo",
            "questions": [
                {
                    "question": "方案？",
                    "options": ["A", "B"],
                    "multi_select": False,
                    "allow_free_text": True,
                    "selected": None,
                },
                {
                    "question": "模块？",
                    "options": ["X", "Y"],
                    "multi_select": True,
                    "allow_free_text": True,
                    "selected": [],
                },
            ],
        },
        ttl_s=60,
    )


def test_multi_question_free_text_overrides_options(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = _multi_question_free_text_pending(store)
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    handler({"pending_id": pending.id, "choice": "pick:0:0"}, "ou_ok", "e1", "c", "m")
    handler({"pending_id": pending.id, "choice": "toggle:1:0"}, "ou_ok", "e2", "c", "m")
    result = handler(
        {"pending_id": pending.id, "choice": "submit"},
        "ou_ok",
        "e3",
        "c",
        "m",
        {
            "form_value": {"answer_0": "补充一", "answer_1": "补充二"},
            "value": {},
        },
    )

    assert result["ok"] is True
    assert store.get(pending.id).status == "claimed"
    answer = json.loads(store.get(pending.id).answer.split(":", 1)[1])
    assert answer["answers"][0] == {"selected": [], "text": "补充一"}
    assert answer["answers"][1] == {"selected": [], "text": "补充二"}
    content = _card_text(result["update"])
    assert "补充一" in content and "补充二" in content


def test_multi_question_free_text_allows_option_only(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = _multi_question_free_text_pending(store)
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    handler({"pending_id": pending.id, "choice": "pick:0:0"}, "ou_ok", "e1", "c", "m")
    handler({"pending_id": pending.id, "choice": "toggle:1:1"}, "ou_ok", "e2", "c", "m")
    result = handler(
        {"pending_id": pending.id, "choice": "submit"}, "ou_ok", "e3", "c", "m"
    )

    assert result["ok"] is True
    assert store.get(pending.id).status == "claimed"
    answer = json.loads(store.get(pending.id).answer.split(":", 1)[1])
    assert answer["answers"][0] == {"selected": [0], "text": ""}
    assert answer["answers"][1] == {"selected": [1], "text": ""}


def test_multi_question_text_only_satisfies_questions(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = _multi_question_free_text_pending(store)
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    result = handler(
        {"pending_id": pending.id, "choice": "submit"},
        "ou_ok",
        "e1",
        "c",
        "m",
        {
            "form_value": {"answer_0": "自定义方案", "answer_1": "自定义模块"},
            "value": {},
        },
    )

    assert result["ok"] is True
    assert store.get(pending.id).status == "claimed"
    content = _card_text(result["update"])
    assert "自定义方案" in content and "自定义模块" in content


def test_multi_question_free_text_missing_is_rejected(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = _multi_question_free_text_pending(store)
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    result = handler(
        {"pending_id": pending.id, "choice": "submit"}, "ou_ok", "e1", "c", "m"
    )

    assert result["ok"] is False
    assert store.get(pending.id).status == "open"
    assert "请回答所有问题" in result["toast"]["content"]
    # No card update: it would rebuild the form and clear typed text.
    assert "update" not in result
    assert store.get(pending.id).payload["questions"][0]["selected"] is None


def test_multi_question_free_text_selection_does_not_update_card(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = _multi_question_free_text_pending(store)
    notices: list[tuple[str, str]] = []
    handler = make_action_handler(
        _config(tmp_path),
        PendingBroker(store),
        store,
        EventDeduper(tmp_path / "d.json"),
        notify=lambda chat_id, text: notices.append((chat_id, text)),
    )

    result = handler(
        {"pending_id": pending.id, "choice": "pick:0:0"}, "ou_ok", "e1", "c", "m"
    )

    assert result["ok"] is True
    assert "update" not in result
    assert store.get(pending.id).status == "open"
    assert store.get(pending.id).payload["questions"][0]["selected"] == 0
    assert notices and "输入内容保留" in notices[0][1]


def test_multi_text_toggle_does_not_update_card(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "multi_text",
        "s1",
        "c1",
        {"project": "demo", "question": "q", "options": ["A", "B"], "selected": []},
        ttl_s=60,
    )
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    result = handler(
        {"pending_id": pending.id, "choice": "toggle:0"}, "ou_ok", "e1", "c", "m"
    )

    assert result["ok"] is True
    assert "update" not in result
    assert store.get(pending.id).payload["selected"] == [0]


def test_single_text_pick_does_not_update_card(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "single_text",
        "s1",
        "c1",
        {"project": "demo", "question": "q", "options": ["A", "B"], "selected": None},
        ttl_s=60,
    )
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    result = handler(
        {"pending_id": pending.id, "choice": "pick:0"}, "ou_ok", "e1", "c", "m"
    )

    assert result["ok"] is True
    assert "update" not in result
    assert store.get(pending.id).payload["selected"] == 0


def test_multi_question_mixed_modes_in_one_card(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "multi_question",
        "s1",
        "c1",
        {
            "project": "demo",
            "questions": [
                {
                    "question": "q1",
                    "options": ["A", "B"],
                    "multi_select": False,
                    "allow_free_text": False,
                    "selected": None,
                },
                {
                    "question": "q2",
                    "options": ["X", "Y"],
                    "multi_select": True,
                    "allow_free_text": False,
                    "selected": [],
                },
                {
                    "question": "q3",
                    "options": ["P", "Q"],
                    "multi_select": False,
                    "allow_free_text": True,
                    "selected": None,
                },
                {
                    "question": "q4",
                    "options": ["M", "N"],
                    "multi_select": True,
                    "allow_free_text": True,
                    "selected": [],
                },
            ],
        },
        ttl_s=60,
    )
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    handler({"pending_id": pending.id, "choice": "pick:0:0"}, "ou_ok", "e1", "c", "m")
    handler({"pending_id": pending.id, "choice": "toggle:1:0"}, "ou_ok", "e2", "c", "m")
    handler({"pending_id": pending.id, "choice": "toggle:1:1"}, "ou_ok", "e3", "c", "m")
    handler({"pending_id": pending.id, "choice": "pick:2:1"}, "ou_ok", "e4", "c", "m")
    handler({"pending_id": pending.id, "choice": "toggle:3:0"}, "ou_ok", "e5", "c", "m")
    result = handler(
        {"pending_id": pending.id, "choice": "submit"},
        "ou_ok",
        "e6",
        "c",
        "m",
        {
            "form_value": {"answer_2": "自定义C", "answer_3": "补充D"},
            "value": {},
        },
    )

    assert result["ok"] is True
    assert store.get(pending.id).status == "claimed"
    answer = json.loads(store.get(pending.id).answer.split(":", 1)[1])
    assert answer["answers"] == [
        {"selected": [0], "text": ""},
        {"selected": [0, 1], "text": ""},
        {"selected": [], "text": "自定义C"},
        {"selected": [], "text": "补充D"},
    ]
    content = _card_text(result["update"])
    assert "A" in content and "X" in content and "Y" in content
    assert "自定义C" in content and "补充D" in content


def test_multi_question_duplicate_submit_is_idempotent(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = _multi_question_pending(store)
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    handler({"pending_id": pending.id, "choice": "pick:0:0"}, "ou_ok", "e1", "c", "m")
    handler({"pending_id": pending.id, "choice": "toggle:1:0"}, "ou_ok", "e2", "c", "m")
    first = handler(
        {"pending_id": pending.id, "choice": "submit"}, "ou_ok", "e3", "c", "m"
    )
    assert first["ok"] is True
    answer = store.get(pending.id).answer

    second = handler(
        {"pending_id": pending.id, "choice": "submit"}, "ou_ok", "e4", "c", "m"
    )
    assert second["ok"] is True
    assert store.get(pending.id).status == "claimed"
    assert store.get(pending.id).answer == answer


def test_single_text_select_value(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "single_text",
        "s1",
        "c1",
        {"project": "demo", "question": "q", "options": ["A", "B"], "selected": None},
        ttl_s=60,
    )
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    result = handler(
        {"pending_id": pending.id, "choice": "submit"},
        "ou_ok",
        "e1",
        "c",
        "m",
        {"form_value": {"choice_0": "1"}, "value": {}},
    )

    assert result["ok"] is True
    answer = json.loads(store.get(pending.id).answer.split(":", 1)[1])
    assert answer["selected"] == 1
    assert answer["text"] == ""


def test_multi_text_select_values(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "multi_text",
        "s1",
        "c1",
        {"project": "demo", "question": "q", "options": ["A", "B"], "selected": []},
        ttl_s=60,
    )
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    result = handler(
        {"pending_id": pending.id, "choice": "submit"},
        "ou_ok",
        "e1",
        "c",
        "m",
        {"form_value": {"choice_0": ["0", "1"]}, "value": {}},
    )

    assert result["ok"] is True
    answer = json.loads(store.get(pending.id).answer.split(":", 1)[1])
    assert answer["selected"] == [0, 1]
    assert answer["text"] == ""


def test_multi_question_select_values_with_text_override(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "multi_question",
        "s1",
        "c1",
        {
            "project": "demo",
            "questions": [
                {
                    "question": "q0",
                    "options": ["A", "B"],
                    "multi_select": False,
                    "allow_free_text": False,
                    "selected": None,
                },
                {
                    "question": "q1",
                    "options": ["X", "Y"],
                    "multi_select": False,
                    "allow_free_text": True,
                    "selected": None,
                },
            ],
        },
        ttl_s=60,
    )
    handler = make_action_handler(
        _config(tmp_path), PendingBroker(store), store, EventDeduper(tmp_path / "d.json")
    )

    result = handler(
        {"pending_id": pending.id, "choice": "submit"},
        "ou_ok",
        "e1",
        "c",
        "m",
        {
            "form_value": {
                "choice_0": "1",
                "choice_1": "0",
                "answer_1": "自定义",
            },
            "value": {},
        },
    )

    assert result["ok"] is True
    answer = json.loads(store.get(pending.id).answer.split(":", 1)[1])
    assert answer["answers"] == [
        {"selected": [1], "text": ""},
        {"selected": [], "text": "自定义"},
    ]


def test_tool_result_keeps_the_users_exact_answer():
    value = "token=" + "abc" + "-123"
    result = _tool_text(value)
    assert result["content"][0]["text"] == value
