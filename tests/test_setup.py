from pathlib import Path

from bridge.setup import SetupState


class Clock:
    def __init__(self, now: float = 1000.0):
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_setup_lifecycle(tmp_path: Path):
    clock = Clock()
    state = SetupState(tmp_path / "setup-state.json", clock=clock)

    assert not state.is_active()
    state.start(ttl_s=60)
    assert state.is_active()

    assert state.claim_operator("ou_first")
    assert not state.claim_operator("ou_second")
    assert state.claim_operator("ou_first")

    assert state.note_binding("oc_1", "E:\\demo") is True
    assert not state.is_active()
    info = state.describe()
    assert info["operator_open_id"] == "ou_first"
    assert info["chat_id"] == "oc_1"
    assert info["project"] == "E:\\demo"


def test_setup_expires(tmp_path: Path):
    clock = Clock()
    state = SetupState(tmp_path / "setup-state.json", clock=clock)
    state.start(ttl_s=30)
    clock.advance(31)

    assert not state.is_active()
    assert not state.claim_operator("ou_1")


def test_binding_without_operator_does_not_complete(tmp_path: Path):
    state = SetupState(tmp_path / "setup-state.json")
    state.start(ttl_s=60)

    assert state.note_binding("oc_1", "E:\\demo") is False
    assert state.is_active()
