from pathlib import Path

from bridge.config import Config
from bridge.onboarding import OnboardingScanner, OnboardingState


class FakeTransport:
    def __init__(self, chats):
        self.chats = chats
        self.cards = []

    def list_chats(self):
        return list(self.chats)

    def send_card(self, chat_id, card):
        self.cards.append((chat_id, card))
        return f"om_{len(self.cards)}"


def test_state_marks_and_prunes(tmp_path: Path):
    path = tmp_path / "onboarding.json"
    state = OnboardingState(path)

    assert state.should_send("oc_1")
    state.mark_sent("oc_1")
    assert not state.should_send("oc_1")

    reloaded = OnboardingState(path)
    assert not reloaded.should_send("oc_1")

    state.mark_sent("oc_2")
    state.retain({"oc_1"})
    assert state.should_send("oc_2")


def test_scanner_sends_only_to_unconfigured_new_groups(tmp_path: Path):
    config = Config(
        "app",
        "secret",
        tmp_path,
        project_chats={"E:\\project": "oc_bound"},
    )
    transport = FakeTransport(
        [
            {"chat_id": "oc_bound", "name": "bound"},
            {"chat_id": "oc_new", "name": "new"},
        ]
    )
    state = OnboardingState(tmp_path / "onboarding.json")
    scanner = OnboardingScanner(config, transport, state, interval_s=5)

    assert scanner.scan() == 1
    assert transport.cards[0][0] == "oc_new"
    assert transport.cards[0][1]["header"]["title"]["content"] == "初始化配置"

    assert scanner.scan() == 0
    assert len(transport.cards) == 1


def test_scanner_retains_only_current_chats(tmp_path: Path):
    config = Config("app", "secret", tmp_path)
    transport = FakeTransport([{"chat_id": "oc_1", "name": "one"}])
    state = OnboardingState(tmp_path / "onboarding.json")
    state.mark_sent("oc_removed")
    scanner = OnboardingScanner(config, transport, state, interval_s=5)

    scanner.scan()

    assert state.should_send("oc_removed")
