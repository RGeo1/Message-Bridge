import json
from pathlib import Path

from bridge.claude_host import _tool_text
from bridge.config import Config
from bridge.idempotency import EventDeduper
from bridge.main import make_action_handler
from bridge.sessions import PendingBroker, PendingStore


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
    assert result["update"]["header"]["title"]["content"].startswith("已处理")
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
    assert result["update"]["header"]["title"]["content"].startswith("已处理")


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
    assert "已过期" in result["update"]["elements"][0]["content"]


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
    assert "A" in submitted["update"]["elements"][0]["content"]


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
    assert "至少选择一个" in result["update"]["elements"][0]["content"]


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
    assert "请加日志" in result["update"]["elements"][0]["content"]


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
    assert "请输入内容" in result["update"]["elements"][0]["content"]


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
    content = result["update"]["elements"][0]["content"]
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
    assert "自定义说明" in result["update"]["elements"][0]["content"]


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
    assert "请选择一个选项或输入内容" in result["update"]["elements"][0]["content"]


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
    content = result["update"]["elements"][0]["content"]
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
    assert "至少选择一个或输入内容" in result["update"]["elements"][0]["content"]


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
    content = submitted["update"]["elements"][0]["content"]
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
    assert "请回答所有问题" in result["update"]["elements"][0]["content"]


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
    content = result["update"]["elements"][0]["content"]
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
    content = result["update"]["elements"][0]["content"]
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
    content = result["update"]["elements"][0]["content"]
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
