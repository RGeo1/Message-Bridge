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
    # The state config is authoritative when it lists operators.
    assert config.allowed_open_ids == {"ou_3"}


def test_progress_config_parsing(tmp_path: Path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    monkeypatch.setattr(config_module, "default_state_dir", lambda: state)
    monkeypatch.setenv("FEISHU_APP_ID", "cli_test")
    monkeypatch.setenv("FEISHU_APP_SECRET", "secret_test")
    monkeypatch.setenv("ALLOWED_OPEN_IDS", "ou_1")
    (state / "config.toml").write_text(
        'progress_mode = "milestones"\n'
        'progress_style = "detailed"\n'
        "progress_interval_s = 30\n"
        "progress_active_idle_s = 45\n"
        "progress_min_gap_s = 20\n"
        "progress_max_gap_s = 120\n",
        encoding="utf-8",
    )

    config = config_module.load_config(tmp_path / "demo")

    assert config.progress_mode == "milestones"
    assert config.progress_style == "detailed"
    assert config.progress_interval_s == 30
    assert config.progress_active_idle_s == 45
    assert config.progress_min_gap_s == 20
    assert config.progress_max_gap_s == 120


def test_progress_config_invalid_values_fall_back(tmp_path: Path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    monkeypatch.setattr(config_module, "default_state_dir", lambda: state)
    monkeypatch.setenv("FEISHU_APP_ID", "cli_test")
    monkeypatch.setenv("FEISHU_APP_SECRET", "secret_test")
    monkeypatch.setenv("ALLOWED_OPEN_IDS", "ou_1")
    (state / "config.toml").write_text(
        'progress_mode = "sometimes"\n'
        'progress_style = "fancy"\n'
        "progress_interval_s = 1\n"
        "progress_min_gap_s = 2\n"
        "progress_max_gap_s = 3\n",
        encoding="utf-8",
    )

    config = config_module.load_config(tmp_path / "demo")

    assert config.progress_mode == "auto"
    assert config.progress_style == "compact"
    assert config.progress_interval_s == 5
    assert config.progress_min_gap_s == 5
    assert config.progress_max_gap_s == 5


def test_config_whitelist_overrides_env(tmp_path: Path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    monkeypatch.setattr(config_module, "default_state_dir", lambda: state)
    monkeypatch.setenv("FEISHU_APP_ID", "cli_test")
    monkeypatch.setenv("FEISHU_APP_SECRET", "secret_test")
    monkeypatch.setenv("ALLOWED_OPEN_IDS", "ou_env")
    (state / "config.toml").write_text(
        'allowed_open_ids = ["ou_config"]\n', encoding="utf-8"
    )

    config = config_module.load_config(tmp_path / "demo")

    assert config.allowed_open_ids == {"ou_config"}


def test_env_whitelist_is_used_when_config_has_none(tmp_path: Path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    monkeypatch.setattr(config_module, "default_state_dir", lambda: state)
    monkeypatch.setenv("FEISHU_APP_ID", "cli_test")
    monkeypatch.setenv("FEISHU_APP_SECRET", "secret_test")
    monkeypatch.setenv("ALLOWED_OPEN_IDS", "ou_env")
    (state / "config.toml").write_text("", encoding="utf-8")

    config = config_module.load_config(tmp_path / "demo")

    assert config.allowed_open_ids == {"ou_env"}


def test_project_for_chat_reverse_lookup(tmp_path: Path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    config = config_module.Config(
        "app",
        "secret",
        tmp_path,
        project_chats={str(first): "oc_first", str(second): "oc_second"},
        default_chat_id="oc_default",
    )

    assert config.project_for_chat("oc_first") == str(first)
    assert config.project_for_chat("oc_second") == str(second)
    assert config.project_for_chat("oc_default") is None
    assert config.project_for_chat("") is None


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
