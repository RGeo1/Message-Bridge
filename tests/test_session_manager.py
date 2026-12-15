import asyncio
from pathlib import Path

import pytest

from bridge.config import Config
from bridge.session_manager import (
    SessionManager,
    SessionRecord,
    validate_permission_mode,
)
from bridge.sessions import PendingBroker, PendingStore


class FakeTransport:
    def __init__(self):
        self.updates: list[tuple[str, dict]] = []

    def update_card(self, message_id: str, card: dict) -> None:
        self.updates.append((message_id, card))


def _manager(tmp_path: Path):
    project = tmp_path / "demo"
    project.mkdir()
    config = Config(
        "app",
        "secret",
        tmp_path,
        project_chats={str(project): "oc_1"},
    )
    store = PendingStore(tmp_path / "pending.json")
    broker = PendingBroker(store)
    transport = FakeTransport()
    manager = SessionManager(config, transport, store, broker)
    return manager, store, transport, str(project)


def _record(project: str, session_id: str = "abcdef123456", sdk_id: str = "sdk1"):
    return SessionRecord(
        id=session_id,
        project=project,
        chat_id="oc_1",
        permission_mode="default",
        display_name="demo · abcd",
        session_id=sdk_id,
    )


def test_valid_permission_mode_is_returned():
    assert validate_permission_mode("plan") == "plan"
    assert validate_permission_mode("default") == "default"


def test_unknown_permission_mode_is_rejected():
    with pytest.raises(ValueError):
        validate_permission_mode("root")


def test_stop_resolves_prefix_and_cancels(tmp_path: Path):
    async def scenario():
        manager, _, _, project = _manager(tmp_path)
        loop = asyncio.get_running_loop()
        manager.bind_loop(loop)
        record = _record(project)
        record.task = loop.create_task(asyncio.sleep(60))
        manager._records[record.id] = record

        result = manager.stop("abcdef")
        assert result["state"] == "stopped"
        for _ in range(3):
            await asyncio.sleep(0)
        assert record.task.cancelled()
        manager.shutdown()

    asyncio.run(scenario())


def test_stop_unknown_and_ambiguous(tmp_path: Path):
    manager, _, _, project = _manager(tmp_path)
    manager._records["abc11111"] = _record(project, "abc11111")
    manager._records["abc22222"] = _record(project, "abc22222")

    with pytest.raises(ValueError, match="找不到"):
        manager.stop("zzz")
    with pytest.raises(ValueError, match="不唯一"):
        manager.stop("abc")


def test_stop_non_running_is_idempotent(tmp_path: Path):
    manager, _, transport, project = _manager(tmp_path)
    record = _record(project)
    record.state = "done"
    manager._records[record.id] = record

    result = manager.stop(record.id)
    assert result["state"] == "done"
    assert transport.updates == []


def test_stop_finishes_open_pendings(tmp_path: Path):
    manager, store, transport, project = _manager(tmp_path)
    record = _record(project)
    manager._records[record.id] = record

    mine = store.create("question", "sdk1", "oc_1", {"question": "q"}, 600)
    store.set_message(mine.id, "om_mine")
    other = store.create("question", "sdk2", "oc_1", {"question": "q"}, 600)

    manager.stop(record.id)

    assert store.get(mine.id).status == "stopped"
    assert store.get(other.id).status == "open"
    assert len(transport.updates) == 1
    assert transport.updates[0][0] == "om_mine"
    assert "已停止" in str(transport.updates[0][1])


def test_shutdown_marks_running_stopped(tmp_path: Path):
    async def scenario():
        manager, _, _, project = _manager(tmp_path)
        loop = asyncio.get_running_loop()
        manager.bind_loop(loop)
        record = _record(project)
        record.task = loop.create_task(asyncio.sleep(60))
        manager._records[record.id] = record

        manager.shutdown()
        assert record.state == "stopped"
        for _ in range(3):
            await asyncio.sleep(0)
        assert record.task.cancelled()

    asyncio.run(scenario())
