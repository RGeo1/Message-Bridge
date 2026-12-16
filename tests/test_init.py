import json
from pathlib import Path

import bridge.init_wizard as init_module


class FakeResponse:
    def __init__(self, payload: dict):
        self._body = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self._body


def test_verify_credentials_success(monkeypatch):
    monkeypatch.setattr(
        init_module.urllib.request,
        "urlopen",
        lambda request, timeout: FakeResponse({"code": 0}),
    )
    ok, message = init_module.verify_credentials("cli_x", "secret")
    assert ok is True
    assert message == "ok"


def test_verify_credentials_failure(monkeypatch):
    monkeypatch.setattr(
        init_module.urllib.request,
        "urlopen",
        lambda request, timeout: FakeResponse({"code": 10003, "msg": "invalid"}),
    )
    ok, message = init_module.verify_credentials("cli_x", "bad")
    assert ok is False
    assert "invalid" in message


def test_write_env_preserves_other_keys(tmp_path: Path):
    path = tmp_path / ".env"
    path.write_text(
        "# comment\nALLOWED_OPEN_IDS=ou_1\nFEISHU_APP_ID=old\n",
        encoding="utf-8",
    )

    init_module.write_env(path, "cli_new", "secret_new")

    text = path.read_text(encoding="utf-8")
    assert "# comment" in text
    assert "ALLOWED_OPEN_IDS=ou_1" in text
    assert "FEISHU_APP_ID=cli_new" in text
    assert "FEISHU_APP_SECRET=secret_new" in text
    assert "FEISHU_APP_ID=old" not in text
