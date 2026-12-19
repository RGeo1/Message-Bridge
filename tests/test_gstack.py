from pathlib import Path

from bridge import gstack


def test_set_destructive_guard_round_trip(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("GSTACK_HOME", str(tmp_path))
    config = tmp_path / "config.yaml"
    config.write_text("theme: dark\n", encoding="utf-8")

    assert gstack.set_destructive_guard(False) is True
    text = config.read_text(encoding="utf-8")
    assert "destructive_guard: off" in text
    assert "theme: dark" in text

    assert gstack.set_destructive_guard(True) is True
    assert "destructive_guard: on" in config.read_text(encoding="utf-8")


def test_missing_gstack_is_noop(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("GSTACK_HOME", str(tmp_path / "missing"))
    assert gstack.set_destructive_guard(False) is False
