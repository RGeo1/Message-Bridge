from pathlib import Path

import bridge.config as config_module


def test_load_config_reads_toml_and_env(tmp_path: Path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    monkeypatch.setattr(config_module, "default_state_dir", lambda: state)
    monkeypatch.setenv("FEISHU_APP_ID", "cli_test")
    monkeypatch.setenv("FEISHU_APP_SECRET", "secret_test")
    monkeypatch.setenv("ALLOWED_OPEN_IDS", "ou_1,ou_2")

    project = tmp_path / "demo"
    project.mkdir()
    (state / "config.toml").write_text(
        'default_chat_id = "oc_default"\n'
        'allowed_open_ids = ["ou_3"]\n'
        f"[projects.'{project}']\n"
        'chat_id = "oc_project"\n',
        encoding="utf-8",
    )

    config = config_module.load_config(project)

    assert config.app_id == "cli_test"
    assert config.app_secret == "secret_test"
    assert config.chat_id_for(project) == "oc_project"
    assert config.default_chat_id == "oc_default"
    assert config.allowed_open_ids == {"ou_1", "ou_2", "ou_3"}


def test_unmapped_project_falls_back_to_default(tmp_path: Path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    monkeypatch.setattr(config_module, "default_state_dir", lambda: state)
    monkeypatch.setenv("FEISHU_APP_ID", "cli_test")
    monkeypatch.setenv("FEISHU_APP_SECRET", "secret_test")
    monkeypatch.setenv("ALLOWED_OPEN_IDS", "ou_1")
    (state / "config.toml").write_text('default_chat_id = "oc_default"\n', encoding="utf-8")

    config = config_module.load_config(tmp_path / "other")

    assert config.chat_id_for(tmp_path / "other") == "oc_default"
