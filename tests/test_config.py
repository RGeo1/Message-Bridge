import json
from pathlib import Path

import pytest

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


def _load_state_config(tmp_path: Path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir(exist_ok=True)
    monkeypatch.setattr(config_module, "default_state_dir", lambda: state)
    monkeypatch.setenv("FEISHU_APP_ID", "cli_test")
    monkeypatch.setenv("FEISHU_APP_SECRET", "secret_test")
    monkeypatch.setenv("ALLOWED_OPEN_IDS", "ou_1")
    return state, config_module.load_config(tmp_path / "demo")


def test_bind_project_persists_and_reloads(tmp_path: Path, monkeypatch):
    state, config = _load_state_config(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    project.mkdir()

    bound = config.bind_project("oc_1", str(project))

    assert config.project_for_chat("oc_1") == bound
    assert (state / "bindings.json").is_file()

    reloaded = config_module.load_config(tmp_path / "demo")
    assert reloaded.project_for_chat("oc_1") == bound


def test_bind_project_rejects_relative_and_missing(tmp_path: Path, monkeypatch):
    _, config = _load_state_config(tmp_path, monkeypatch)

    with pytest.raises(ValueError, match="绝对路径"):
        config.bind_project("oc_1", "relative/dir")
    with pytest.raises(ValueError, match="不存在"):
        config.bind_project("oc_1", str(tmp_path / "missing"))


def test_bind_project_rejects_same_dir_for_another_chat(tmp_path: Path, monkeypatch):
    _, config = _load_state_config(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    project.mkdir()
    config.bind_project("oc_1", str(project))

    with pytest.raises(ValueError, match="另一个群"):
        config.bind_project("oc_2", str(project))


def test_bind_allows_stale_chat_reuse(tmp_path: Path, monkeypatch):
    _, config = _load_state_config(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    project.mkdir()
    config.bind_project("oc_old", str(project))

    with pytest.raises(ValueError, match="另一个群"):
        config.bind_project(
            "oc_new", str(project), is_chat_alive=lambda chat: True
        )

    bound = config.bind_project(
        "oc_new", str(project), is_chat_alive=lambda chat: False
    )

    assert config.project_for_chat("oc_new") == bound
    assert config.project_for_chat("oc_old") is None
    reloaded = config_module.load_config(tmp_path / "demo")
    assert reloaded.project_for_chat("oc_new") == bound
    assert reloaded.project_for_chat("oc_old") is None


def test_rebind_replaces_mapping(tmp_path: Path, monkeypatch):
    state, config = _load_state_config(tmp_path, monkeypatch)
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()

    config.bind_project("oc_1", str(first))
    with pytest.raises(ValueError, match="已绑定"):
        config.bind_project("oc_1", str(second))
    bound = config.bind_project("oc_1", str(second), rebind=True)

    assert config.project_for_chat("oc_1") == bound
    reloaded = config_module.load_config(tmp_path / "demo")
    assert reloaded.project_for_chat("oc_1") == bound
    assert "first" not in reloaded.project_for_chat("oc_1")


def test_dynamic_binding_overrides_config_toml(tmp_path: Path, monkeypatch):
    state, _ = _load_state_config(tmp_path, monkeypatch)
    static = tmp_path / "static"
    dynamic = tmp_path / "dynamic"
    static.mkdir()
    dynamic.mkdir()
    (state / "config.toml").write_text(
        f'[projects.{json.dumps(str(static))}]\nchat_id = "oc_1"\n',
        encoding="utf-8",
    )
    (state / "bindings.json").write_text(
        json.dumps({"projects": {str(dynamic): "oc_1"}}), encoding="utf-8"
    )

    config = config_module.load_config(tmp_path / "demo")

    assert config.project_for_chat("oc_1") == str(dynamic)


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


def test_add_operator_persists(tmp_path: Path, monkeypatch):
    state, config = _load_state_config(tmp_path, monkeypatch)

    config.add_operator("ou_new")

    assert "ou_new" in config.allowed_open_ids
    assert (state / "operators.json").is_file()
    reloaded = config_module.load_config(tmp_path / "demo")
    assert "ou_new" in reloaded.allowed_open_ids


def test_dynamic_operators_merge_with_config_whitelist(tmp_path: Path, monkeypatch):
    state, _ = _load_state_config(tmp_path, monkeypatch)
    (state / "config.toml").write_text(
        'allowed_open_ids = ["ou_config"]\n', encoding="utf-8"
    )
    (state / "operators.json").write_text(
        json.dumps({"allowed_open_ids": ["ou_dynamic"]}), encoding="utf-8"
    )

    config = config_module.load_config(tmp_path / "demo")

    assert config.allowed_open_ids == {"ou_config", "ou_dynamic"}


def test_hook_timeout_config_parsing(tmp_path: Path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    monkeypatch.setattr(config_module, "default_state_dir", lambda: state)
    monkeypatch.setenv("FEISHU_APP_ID", "cli_test")
    monkeypatch.setenv("FEISHU_APP_SECRET", "secret_test")
    monkeypatch.setenv("ALLOWED_OPEN_IDS", "ou_1")
    (state / "config.toml").write_text(
        "hook_timeout_s = 2400\nhook_respect_permission_mode = false\n",
        encoding="utf-8",
    )

    config = config_module.load_config(tmp_path / "demo")

    assert config.hook_timeout_s == 2400
    assert config.hook_respect_permission_mode is False


def test_onboarding_config_parsing(tmp_path: Path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    monkeypatch.setattr(config_module, "default_state_dir", lambda: state)
    monkeypatch.setenv("FEISHU_APP_ID", "cli_test")
    monkeypatch.setenv("FEISHU_APP_SECRET", "secret_test")
    monkeypatch.setenv("ALLOWED_OPEN_IDS", "ou_1")
    (state / "config.toml").write_text(
        "onboarding_scan = false\nonboarding_scan_interval_s = 45\n",
        encoding="utf-8",
    )

    config = config_module.load_config(tmp_path / "demo")

    assert config.onboarding_scan is False
    assert config.onboarding_scan_interval_s == 45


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


def test_explicit_chat_lookup_does_not_fall_back(tmp_path: Path):
    project = tmp_path / "demo"
    config = config_module.Config(
        "app",
        "secret",
        tmp_path,
        project_chats={str(project): "oc_demo"},
        default_chat_id="oc_default",
    )

    assert config.explicit_chat_id_for(project) == "oc_demo"
    assert config.explicit_chat_id_for(tmp_path / "other") is None
    assert config.chat_id_for(tmp_path / "other") == "oc_default"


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
