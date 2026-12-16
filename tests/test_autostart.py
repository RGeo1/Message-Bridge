from pathlib import Path

from bridge import autostart


def _project(tmp_path: Path) -> Path:
    project = tmp_path / "project"
    (project / "bridge").mkdir(parents=True)
    return project


def test_enable_and_disable(tmp_path: Path):
    project = _project(tmp_path)
    state = tmp_path / "state"
    startup = tmp_path / "startup"

    result = autostart.enable(project, state_dir=state, start_dir=startup)
    assert result["enabled"] == "true"
    assert Path(result["startup"]).is_file()
    assert Path(result["command"]).is_file()
    assert str(project) in Path(result["command"]).read_text(encoding="utf-8")
    assert "bridge.main serve" in Path(result["command"]).read_text(encoding="utf-8")

    assert autostart.status(state_dir=state, start_dir=startup)["enabled"] == "true"

    autostart.disable(state_dir=state, start_dir=startup)
    assert autostart.status(state_dir=state, start_dir=startup)["enabled"] == "false"
    assert not Path(result["startup"]).exists()
    assert not Path(result["command"]).exists()


def test_enable_accepts_plain_directory_for_wheel_install(tmp_path: Path):
    project = tmp_path / "plain"
    project.mkdir()
    state = tmp_path / "state"
    startup = tmp_path / "startup"

    result = autostart.enable(project, state_dir=state, start_dir=startup)

    assert result["enabled"] == "true"
    command = Path(result["command"]).read_text(encoding="utf-8")
    assert "bridge.main serve" in command
    assert str(project) in command


def test_enable_rejects_missing_directory(tmp_path: Path):
    import pytest

    with pytest.raises(SystemExit):
        autostart.enable(
            tmp_path / "missing",
            state_dir=tmp_path / "s",
            start_dir=tmp_path / "st",
        )


def test_enabled_probe_survives_system_exit(monkeypatch):
    def _raise(*args, **kwargs):
        raise SystemExit("开机自启目前只支持 Windows。")

    monkeypatch.setattr(autostart, "status", _raise)

    assert autostart.enabled(Path("unused")) is False
