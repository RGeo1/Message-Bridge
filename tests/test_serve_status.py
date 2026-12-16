from pathlib import Path

from bridge import serve_status


def test_running_then_stopped_roundtrip(tmp_path: Path):
    serve_status.write_running(tmp_path, pid=1234, now=100.0)
    status = serve_status.read_status(tmp_path)
    assert status is not None
    assert status["state"] == "running"
    assert status["pid"] == 1234

    serve_status.write_stopped(tmp_path, "shutdown", clean=True, now=200.0)
    status = serve_status.read_status(tmp_path)
    assert status is not None
    assert status["state"] == "stopped"
    assert status["clean"] is True
    assert status["reason"] == "shutdown"
    assert status["pid"] == 1234


def test_previous_exit_note_flags_dead_running_pid(
    tmp_path: Path, monkeypatch
):
    serve_status.write_running(tmp_path, pid=999999, now=100.0)
    monkeypatch.setattr(serve_status, "pid_alive", lambda pid: False)

    note = serve_status.previous_exit_note(tmp_path)

    assert note is not None
    assert "没有记录正常退出" in note


def test_previous_exit_note_silent_for_live_pid(tmp_path: Path, monkeypatch):
    serve_status.write_running(tmp_path, pid=4242)
    monkeypatch.setattr(serve_status, "pid_alive", lambda pid: True)

    assert serve_status.previous_exit_note(tmp_path) is None


def test_previous_exit_note_reports_crash(tmp_path: Path):
    serve_status.write_running(tmp_path, pid=1)
    serve_status.write_stopped(tmp_path, "RuntimeError: boom", clean=False)

    note = serve_status.previous_exit_note(tmp_path)

    assert note is not None
    assert "异常退出" in note


def test_previous_exit_note_none_without_status(tmp_path: Path):
    assert serve_status.previous_exit_note(tmp_path) is None


def test_posix_alive_treats_permission_error_as_alive(monkeypatch):
    def _denied(pid, sig):
        raise PermissionError

    monkeypatch.setattr(serve_status.os, "kill", _denied)

    assert serve_status._posix_alive(1234) is True
