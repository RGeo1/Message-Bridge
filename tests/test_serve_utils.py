from pathlib import Path

from bridge import serve_utils
from bridge.config import Config


def _config(tmp_path: Path) -> Config:
    return Config("cli_test", "secret", tmp_path)


def test_ensure_serve_ok_when_already_healthy(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(serve_utils, "serve_healthy", lambda config: True)

    def _boom(*args, **kwargs):
        raise AssertionError("serving already healthy must not spawn a child")

    monkeypatch.setattr(serve_utils.subprocess, "Popen", _boom)

    assert serve_utils.ensure_serve(_config(tmp_path)) is True


def test_ensure_serve_gives_up_when_child_exits_early(
    tmp_path: Path, monkeypatch
):
    class FakeProc:
        def poll(self):
            return 1

    monkeypatch.setattr(serve_utils, "serve_healthy", lambda config: False)
    monkeypatch.setattr(
        serve_utils.subprocess, "Popen", lambda *args, **kwargs: FakeProc()
    )

    assert serve_utils.ensure_serve(_config(tmp_path), wait_s=5) is False
