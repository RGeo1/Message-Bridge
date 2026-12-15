import json
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from bridge.control import ControlServer, read_control, request


class FakeStore:
    def open_items(self):
        return []


class FakeManager:
    def __init__(self):
        self.store = FakeStore()
        self.submitted = []

    def submit(self, project, prompt, permission_mode="default"):
        self.submitted.append((project, prompt, permission_mode))
        return {
            "id": "session-1",
            "project": project,
            "chat_id": "oc_test",
            "permission_mode": permission_mode,
            "display_name": "demo · test",
            "started_at": 0,
            "session_id": "",
            "state": "running",
            "error": "",
        }

    def list(self):
        return []

    def stop(self, session_id):
        if session_id == "missing":
            raise ValueError("找不到会话：missing")
        return {"id": session_id, "state": "stopped"}


def test_control_server_roundtrip(tmp_path: Path):
    manager = FakeManager()
    config = SimpleNamespace(state_dir=tmp_path, project_chats={})
    server = ControlServer(tmp_path, config, manager, port=0)
    port = server.start()
    try:
        assert port > 0
        assert read_control(tmp_path)["port"] == port

        code, body = request(tmp_path, "GET", "/health")
        assert code == 200 and body["ok"] is True

        code, body = request(
            tmp_path,
            "POST",
            "/sessions",
            {"project": str(tmp_path), "prompt": "hello", "permission_mode": "plan"},
        )
        assert code == 202
        assert body["id"] == "session-1"
        assert manager.submitted == [(str(tmp_path), "hello", "plan")]

        code, body = request(tmp_path, "GET", "/sessions")
        assert code == 200 and body["sessions"] == []
    finally:
        server.stop()


def test_control_server_stop_session(tmp_path: Path):
    manager = FakeManager()
    config = SimpleNamespace(state_dir=tmp_path, project_chats={})
    server = ControlServer(tmp_path, config, manager, port=0)
    server.start()
    try:
        code, body = request(tmp_path, "POST", "/stop", {"id": "session-1"})
        assert code == 200
        assert body["state"] == "stopped"

        code, body = request(tmp_path, "POST", "/stop", {"id": "missing"})
        assert code == 404
        assert "找不到" in body["error"]

        code, body = request(tmp_path, "POST", "/stop", {})
        assert code == 400
    finally:
        server.stop()


def test_control_server_rejects_bad_token(tmp_path: Path):
    config = SimpleNamespace(state_dir=tmp_path, project_chats={})
    server = ControlServer(tmp_path, config, FakeManager(), port=0)
    server.start()
    try:
        info = read_control(tmp_path)
        url = f"http://127.0.0.1:{info['port']}/health"
        req = urllib.request.Request(url, headers={"X-Bridge-Token": "wrong"})
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req, timeout=5)
        assert exc.value.code == 401
    finally:
        server.stop()


def test_control_server_validates_payload(tmp_path: Path):
    config = SimpleNamespace(state_dir=tmp_path, project_chats={})
    server = ControlServer(tmp_path, config, FakeManager(), port=0)
    server.start()
    try:
        code, body = request(tmp_path, "POST", "/sessions", {"project": "", "prompt": ""})
        assert code == 400
        assert "required" in body["error"]
    finally:
        server.stop()
