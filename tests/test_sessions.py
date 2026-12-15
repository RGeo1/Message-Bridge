import asyncio
import threading
from pathlib import Path

import pytest

from bridge.sessions import PendingBroker, PendingStore


def test_claim_is_first_wins_and_persists(tmp_path: Path):
    path = tmp_path / "pending.json"
    store = PendingStore(path)
    pending = store.create("question", "s1", "c1", {"project": "demo"}, ttl_s=60)

    first = store.claim(pending.id, "option:0", "ou_1")
    second = store.claim(pending.id, "option:1", "ou_2")

    assert first is not None
    assert first.answer == "option:0"
    assert second is None

    reloaded = PendingStore(path)
    saved = reloaded.get(pending.id)
    assert saved is not None
    assert saved.status == "claimed"
    assert saved.answer == "option:0"


def test_expired_pending_cannot_be_claimed(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create("permission", "s1", "c1", {}, ttl_s=-1)
    assert store.claim(pending.id, "allow", "ou_1") is None
    assert store.get(pending.id).status == "expired"


def test_concurrent_claims_have_one_winner(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create("permission", "s1", "c1", {}, ttl_s=60)
    results: list[object] = []
    barrier = threading.Barrier(8)

    def worker(index: int) -> None:
        barrier.wait()
        results.append(store.claim(pending.id, f"choice-{index}", f"ou_{index}"))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sum(1 for item in results if item is not None) == 1


def test_expire_open_marks_previous_process_items(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create("question", "s1", "c1", {}, ttl_s=60)
    assert store.expire_open() == 1
    assert store.get(pending.id).status == "expired"
    assert store.claim(pending.id, "option:0", "ou_1") is None


def test_toggle_multi_select_then_submit(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create(
        "multi", "s1", "c1", {"options": ["A", "B"], "selected": []}, ttl_s=60
    )

    assert store.toggle(pending.id, 0).payload["selected"] == [0]
    assert store.toggle(pending.id, 1).payload["selected"] == [0, 1]
    assert store.toggle(pending.id, 0).payload["selected"] == [1]
    assert store.toggle(pending.id, 99) is None

    claimed = store.claim(pending.id, "multi:1", "ou_1")
    assert claimed is not None
    assert store.toggle(pending.id, 0) is None


def test_select_question_single_and_multi(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    questions = [
        {
            "question": "q1",
            "options": ["A", "B"],
            "multi_select": False,
            "selected": None,
        },
        {
            "question": "q2",
            "options": ["X", "Y", "Z"],
            "multi_select": True,
            "selected": [],
        },
    ]
    pending = store.create(
        "multi_question",
        "s1",
        "c1",
        {"questions": questions, "project": "demo"},
        ttl_s=60,
    )

    updated = store.select_question(pending.id, 0, 1)
    assert updated.payload["questions"][0]["selected"] == 1
    updated = store.select_question(pending.id, 0, 0)
    assert updated.payload["questions"][0]["selected"] == 0
    updated = store.select_question(pending.id, 1, 0)
    assert updated.payload["questions"][1]["selected"] == [0]
    updated = store.select_question(pending.id, 1, 2)
    assert updated.payload["questions"][1]["selected"] == [0, 2]
    updated = store.select_question(pending.id, 1, 0)
    assert updated.payload["questions"][1]["selected"] == [2]

    assert store.select_question(pending.id, 5, 0) is None
    assert store.select_question(pending.id, 0, 9) is None
    assert store.claim(pending.id, "multi_question:{}", "ou_1") is not None
    assert store.select_question(pending.id, 0, 0) is None


def test_broker_resolves_from_another_thread(tmp_path: Path):
    async def scenario() -> None:
        store = PendingStore(tmp_path / "pending.json")
        broker = PendingBroker(store)
        broker.bind_loop(asyncio.get_running_loop())
        pending = broker.create("question", "s1", "c1", {}, ttl_s=60)

        threading.Timer(
            0.01, broker.resolve, args=(pending.id, "option:1", "ou_1")
        ).start()

        answer = await broker.wait(pending, timeout_s=2)
        assert answer == "option:1"
        assert store.get(pending.id).status == "claimed"

    asyncio.run(scenario())


def test_broker_timeout_marks_expired(tmp_path: Path):
    async def scenario() -> None:
        store = PendingStore(tmp_path / "pending.json")
        broker = PendingBroker(store)
        broker.bind_loop(asyncio.get_running_loop())
        pending = broker.create("question", "s1", "c1", {}, ttl_s=60)

        with pytest.raises(asyncio.TimeoutError):
            await broker.wait(pending, timeout_s=0.01)
        assert store.get(pending.id).status == "expired"

    asyncio.run(scenario())


def test_pending_lookup_by_message_id(tmp_path: Path):
    store = PendingStore(tmp_path / "pending.json")
    pending = store.create("text", "s1", "c1", {}, ttl_s=60)
    store.set_message(pending.id, "om_1")

    assert store.find_open_by_message("om_1").id == pending.id
    assert store.find_open_by_message("om_missing") is None

    store.finish(pending.id)
    assert store.find_open_by_message("om_1") is None
