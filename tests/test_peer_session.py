import json
from pathlib import Path

import pytest

from bridge import peer_session


@pytest.fixture
def sessions_dir(tmp_path: Path, monkeypatch):
    directory = tmp_path / "sessions"
    directory.mkdir()
    monkeypatch.setattr(peer_session, "SESSIONS_DIR", directory)
    return directory


def _write_session(
    sessions_dir: Path,
    *,
    pid: int,
    cwd: Path,
    kind: str = "interactive",
    protocol: int = 1,
    session_id: str = "abcd1234-0000-0000-0000-000000000000",
    token: str = "peer-token",
):
    data = {
        "pid": pid,
        "sessionId": session_id,
        "cwd": str(cwd),
        "kind": kind,
        "peerProtocol": protocol,
        "messagingSocketPath": "\\\\.\\pipe\\LOCAL\\cc-msg-test",
    }
    (sessions_dir / f"{pid}.json").write_text(json.dumps(data), encoding="utf-8")
    (sessions_dir / f"{pid}.deadbeef.key").write_text(
        json.dumps({"peerToken": token}), encoding="utf-8"
    )


def test_find_session_matches_project(tmp_path: Path, sessions_dir: Path):
    project = tmp_path / "demo"
    project.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    _write_session(sessions_dir, pid=1, cwd=project)
    _write_session(sessions_dir, pid=2, cwd=other)

    session = peer_session.find_session(project)
    assert session["pid"] == 1
    assert session["sessionId"].startswith("abcd1234")


def test_find_session_requires_interactive_and_protocol(tmp_path: Path, sessions_dir: Path):
    project = tmp_path / "demo"
    project.mkdir()
    _write_session(sessions_dir, pid=3, cwd=project, kind="background")
    with pytest.raises(peer_session.PeerError, match="没有活跃"):
        peer_session.find_session(project)

    _write_session(sessions_dir, pid=4, cwd=project, protocol=2)
    with pytest.raises(peer_session.PeerError, match="协议版本"):
        peer_session.find_session(project)


def test_deliver_writes_auth_and_user_frames(tmp_path: Path, sessions_dir: Path):
    project = tmp_path / "demo"
    project.mkdir()
    _write_session(sessions_dir, pid=5, cwd=project, token="secret-token")

    captured: list[tuple[str, bytes, float]] = []

    def fake_write(path: str, payload: bytes, timeout: float) -> None:
        captured.append((path, payload, timeout))

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(peer_session, "_write_pipe", fake_write)
    try:
        label = peer_session.deliver(project, "继续执行")
    finally:
        monkeypatch.undo()

    assert label == "abcd1234"
    assert len(captured) == 1
    path, payload, timeout = captured[0]
    assert path.endswith("cc-msg-test")
    assert timeout > 0
    lines = payload.decode("utf-8").splitlines()
    auth = json.loads(lines[0])
    user = json.loads(lines[1])
    assert auth == {"type": "auth", "token": "secret-token"}
    assert user["type"] == "user"
    assert user["message"] == {"role": "user", "content": "继续执行"}
