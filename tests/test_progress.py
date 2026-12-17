import json
from pathlib import Path

from bridge.config import Config
from bridge.progress import ProgressController, ProgressPrefs, text_chunks


class FakeTransport:
    def __init__(self):
        self.cards: list[tuple[str, dict]] = []
        self.texts: list[tuple[str, str]] = []
        self.fail = False

    def send_card(self, chat_id: str, card: dict) -> str:
        if self.fail:
            raise RuntimeError("feishu down")
        self.cards.append((chat_id, card))
        return f"om_{len(self.cards)}"

    def send_text(self, chat_id: str, text: str) -> None:
        if self.fail:
            raise RuntimeError("feishu down")
        self.texts.append((chat_id, text))

    def update_card(self, message_id: str, card: dict) -> None:
        pass


class Clock:
    def __init__(self, now: float = 1000.0):
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _controller(tmp_path: Path, idle: list[float] | None = None, **overrides):
    values = {
        "progress_mode": "auto",
        "progress_style": "compact",
        "progress_interval_s": 60.0,
        "progress_active_idle_s": 120.0,
        "progress_min_gap_s": 60.0,
        "progress_max_gap_s": 600.0,
    }
    values.update(overrides)
    config = Config("app", "secret", tmp_path, **values)
    clock = Clock()
    idle_value = idle if idle is not None else [300.0]
    controller = ProgressController(
        config, clock=clock, idle_seconds=lambda: idle_value[0]
    )
    transport = FakeTransport()
    controller.attach(transport)
    return controller, transport, clock, idle_value


def _text(card: dict) -> str:
    return json.dumps(card, ensure_ascii=False)


def test_off_sends_nothing(tmp_path: Path):
    controller, transport, _, _ = _controller(tmp_path, progress_mode="off")
    reporter = controller.make_reporter("demo", "demo · abcd", "oc_1")

    assert reporter.start() is False
    assert reporter.milestone("Read", {"file_path": "a.py"}) is False
    assert reporter.finish(False, "done") is False
    assert transport.cards == []


def test_start_sends_started_card(tmp_path: Path):
    controller, transport, _, _ = _controller(tmp_path)
    reporter = controller.make_reporter("demo", "demo · abcd", "oc_1")

    assert reporter.start() is True
    assert len(transport.cards) == 1
    text = _text(transport.cards[0][1])
    assert "已启动" in text
    assert "demo · abcd" in text


def test_auto_suppresses_when_local_user_active(tmp_path: Path):
    controller, transport, clock, idle = _controller(tmp_path)
    reporter = controller.make_reporter("demo", "demo · abcd", "oc_1")
    reporter.start()

    clock.advance(300)
    idle[0] = 30.0  # typing at the computer
    assert reporter.milestone("Read", {"file_path": "a.py"}) is False
    assert len(transport.cards) == 1


def test_auto_sends_when_away_and_gap_elapsed(tmp_path: Path):
    controller, transport, clock, _ = _controller(tmp_path)
    reporter = controller.make_reporter("demo", "demo · abcd", "oc_1")
    reporter.start()

    clock.advance(30)
    assert reporter.milestone("Read", {"file_path": "a.py"}) is False
    clock.advance(30)
    assert reporter.milestone("Edit", {"file_path": "a.py"}) is True
    assert len(transport.cards) == 2
    assert "运行中" in _text(transport.cards[-1][1])


def test_auto_backoff_grows_without_interaction(tmp_path: Path):
    controller, transport, clock, _ = _controller(tmp_path)
    reporter = controller.make_reporter("demo", "demo · abcd", "oc_1")
    reporter.start()

    clock.advance(60)
    assert reporter.milestone("Read", {}) is True  # gap now 90s
    clock.advance(60)
    assert reporter.milestone("Read", {}) is False  # 60 < 90
    clock.advance(40)
    assert reporter.milestone("Read", {}) is True  # 100 >= 90, gap now 135
    assert len(transport.cards) == 3


def test_auto_interaction_resets_gap(tmp_path: Path):
    controller, transport, clock, _ = _controller(tmp_path)
    reporter = controller.make_reporter("demo", "demo · abcd", "oc_1")
    reporter.start()

    clock.advance(60)
    assert reporter.milestone("Read", {}) is True
    clock.advance(60)
    assert reporter.milestone("Read", {}) is False

    controller.note_interaction()
    clock.advance(60)
    assert reporter.milestone("Edit", {}) is True
    assert len(transport.cards) == 3


def test_milestones_first_progress_is_immediate(tmp_path: Path):
    controller, transport, clock, _ = _controller(
        tmp_path, progress_mode="milestones"
    )
    reporter = controller.make_reporter("demo", "demo · abcd", "oc_1")
    reporter.start()

    assert reporter.milestone("Read", {}) is True
    assert reporter.milestone("Edit", {}) is False  # within 10s debounce
    assert len(transport.cards) == 2


def test_milestones_mode_sends_every_milestone_with_debounce(tmp_path: Path):
    controller, transport, clock, _ = _controller(
        tmp_path, progress_mode="milestones"
    )
    reporter = controller.make_reporter("demo", "demo · abcd", "oc_1")
    reporter.start()

    clock.advance(10)
    assert reporter.milestone("Read", {}) is True
    clock.advance(5)
    assert reporter.milestone("Read", {}) is False
    clock.advance(5)
    assert reporter.milestone("Edit", {}) is True
    assert len(transport.cards) == 3


def test_interval_mode_uses_fixed_interval(tmp_path: Path):
    controller, transport, clock, _ = _controller(
        tmp_path, progress_mode="interval", progress_interval_s=30.0
    )
    reporter = controller.make_reporter("demo", "demo · abcd", "oc_1")
    reporter.start()

    clock.advance(20)
    assert reporter.milestone("Read", {}) is False
    clock.advance(10)
    assert reporter.milestone("Read", {}) is True
    clock.advance(10)
    assert reporter.milestone("Read", {}) is False
    assert len(transport.cards) == 2


def test_detailed_style_lists_actions(tmp_path: Path):
    controller, transport, clock, _ = _controller(
        tmp_path, progress_style="detailed", progress_mode="milestones"
    )
    reporter = controller.make_reporter("demo", "demo · abcd", "oc_1")
    reporter.start()

    clock.advance(10)
    reporter.milestone("Read", {"file_path": "a.py"})
    clock.advance(10)
    reporter.milestone("Edit", {"file_path": "b.py"})

    text = _text(transport.cards[-1][1])
    assert "工具调用" in text
    assert "最近动作" in text
    assert "Read" in text and "Edit" in text


def test_compact_style_shows_last_action_only(tmp_path: Path):
    controller, transport, clock, _ = _controller(tmp_path)
    reporter = controller.make_reporter("demo", "demo · abcd", "oc_1")
    reporter.start()

    clock.advance(60)
    reporter.milestone("Read", {"file_path": "a.py"})
    text = _text(transport.cards[-1][1])
    assert "最近" in text
    assert "最近动作" not in text


def test_start_and_progress_cards_carry_stop_button(tmp_path: Path):
    controller, transport, clock, _ = _controller(tmp_path, progress_mode="milestones")
    reporter = controller.make_reporter(
        "demo", "demo · abcd", "oc_1", session_key="abcd1234"
    )
    reporter.start()
    clock.advance(10)
    reporter.milestone("Read", {})

    def values(card):
        return [
            element["value"]
            for element in card["body"]["elements"]
            if element.get("tag") == "button" and isinstance(element.get("value"), dict)
        ]

    assert {"action": "stop_session", "session_id": "abcd1234"} in values(
        transport.cards[0][1]
    )
    assert {"action": "stop_session", "session_id": "abcd1234"} in values(
        transport.cards[1][1]
    )

    reporter.finish(False, "done")
    assert values(transport.cards[-1][1]) == []


def test_finish_sends_terminal_card(tmp_path: Path):
    controller, transport, clock, _ = _controller(tmp_path)
    reporter = controller.make_reporter("demo", "demo · abcd", "oc_1")
    reporter.start()

    clock.advance(10)
    assert reporter.finish(True, "boom") is True
    text = _text(transport.cards[-1][1])
    assert "出错" in text
    assert "boom" in text


def test_finish_sends_full_reply_as_text_when_long(tmp_path: Path):
    controller, transport, clock, _ = _controller(tmp_path)
    reporter = controller.make_reporter("demo", "demo · abcd", "oc_1")
    reporter.start()

    detail = "\n".join(f"第 {index} 行内容" for index in range(600))
    clock.advance(10)
    assert reporter.finish(False, detail) is True

    card_text = _text(transport.cards[-1][1])
    assert "分条发送" in card_text
    assert transport.texts
    sent = "".join(text for _, text in transport.texts)
    assert sent == detail
    assert all(len(text) <= 3500 for _, text in transport.texts)


def test_text_chunks_preserves_blank_lines():
    text = ("a" * 50 + "\n\n") * 100
    chunks = text_chunks(text, 60)
    assert "".join(chunks) == text
    assert all(len(chunk) <= 60 for chunk in chunks)


def test_finish_keeps_long_but_card_sized_detail(tmp_path: Path):
    controller, transport, clock, _ = _controller(tmp_path)
    reporter = controller.make_reporter("demo", "demo · abcd", "oc_1")
    reporter.start()

    detail = "x" * 1400
    clock.advance(10)
    assert reporter.finish(False, detail) is True

    assert detail in _text(transport.cards[-1][1])
    assert transport.texts == []


def test_send_failure_is_swallowed(tmp_path: Path):
    controller, transport, clock, _ = _controller(tmp_path)
    reporter = controller.make_reporter("demo", "demo · abcd", "oc_1")
    transport.fail = True

    assert reporter.start() is False
    clock.advance(60)
    assert reporter.milestone("Read", {}) is False
    assert reporter.finish(False, "done") is False


def test_prefs_persist_and_override_config(tmp_path: Path):
    controller, _, _, _ = _controller(tmp_path, progress_mode="auto")
    assert controller.mode == "auto"
    controller.set_mode("off")
    controller.set_style("detailed")

    second = ProgressController(
        Config("app", "secret", tmp_path, progress_mode="auto"),
        clock=Clock(),
        idle_seconds=lambda: 300.0,
    )
    assert second.mode == "off"
    assert second.style == "detailed"
    assert second.mode_source == "偏好"

    second.reset()
    assert second.mode == "auto"
    assert second.style == "compact"
    assert second.mode_source == "config"


def test_prefs_file_shape(tmp_path: Path):
    path = tmp_path / "progress-prefs.json"
    prefs = ProgressPrefs(path)
    prefs.mode = "milestones"
    prefs.style = "compact"
    prefs.save()

    loaded = ProgressPrefs.load(path)
    assert loaded.mode == "milestones"
    assert loaded.style == "compact"


def test_status_text_reports_sources(tmp_path: Path):
    controller, _, _, _ = _controller(tmp_path)
    text = controller.status_text()
    assert "auto" in text
    assert "config" in text
