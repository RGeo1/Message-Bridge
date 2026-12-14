from pathlib import Path

from bridge.claude_host import _tool_text
from bridge.config import Config
from bridge.idempotency import EventDeduper
from bridge.main import make_action_handler
from bridge.sessions import PendingBroker, PendingStore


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


def test_tool_result_keeps_the_users_exact_answer():
    result = _tool_text("token=abc-123")
    assert result["content"][0]["text"] == "token=abc-123"
