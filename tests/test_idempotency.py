import time
from pathlib import Path

from bridge.idempotency import EventDeduper


def test_retry_is_rejected_and_persisted(tmp_path: Path):
    path = tmp_path / "dedupe.json"
    deduper = EventDeduper(path, ttl_s=60)
    assert deduper.check_and_add("event-1") is True
    assert deduper.check_and_add("event-1") is False

    reloaded = EventDeduper(path, ttl_s=60)
    assert reloaded.check_and_add("event-1") is False


def test_ttl_expiry_allows_the_same_event_again(tmp_path: Path):
    deduper = EventDeduper(tmp_path / "dedupe.json", ttl_s=0.01)
    assert deduper.check_and_add("event-1") is True
    time.sleep(0.02)
    assert deduper.check_and_add("event-1") is True


def test_empty_event_id_is_always_new(tmp_path: Path):
    deduper = EventDeduper(tmp_path / "dedupe.json")
    assert deduper.check_and_add("") is True
    assert deduper.check_and_add("") is True
