import json
import time
from pathlib import Path

from bridge import serve_status
from bridge.config import Config
from bridge.doctor import FAIL, OK, WARN, collect_checks


def _config(state_dir: Path, project: Path, **overrides) -> Config:
    values = {
        "app_id": "cli_test",
        "app_secret": "secret",
        "state_dir": state_dir,
        "project_chats": {str(project): "oc_test"},
        "allowed_open_ids": {"ou_test"},
    }
    values.update(overrides)
    return Config(**values)


def _project(tmp_path: Path) -> Path:
    project = tmp_path / "proj"
    (project / ".claude").mkdir(parents=True)
    (project / ".mcp.json").write_text(
        json.dumps(
            {"mcpServers": {"bridge": {"command": "python", "args": ["-m"]}}}
        ),
        encoding="utf-8",
    )
    (project / ".claude" / "settings.json").write_text(
        json.dumps({"permissions": {"deny": ["AskUserQuestion"]}}),
        encoding="utf-8",
    )
    return project


def _statuses(report) -> dict[str, str]:
    return {check.name: check.status for check in report.checks}


def test_remote_ready_is_all_green(tmp_path: Path):
    project = _project(tmp_path)
    config = _config(tmp_path / "state", project)

    report = collect_checks(
        config,
        project,
        health=True,
        mode="remote",
        hook_projects=[str(project)],
        autostart_enabled=True,
    )

    assert report.exit_code == 0
    assert report.failures == []
    assert "全部检查通过" in report.verdict()
    statuses = _statuses(report)
    assert statuses["hooks"] == OK
    assert statuses["MCP"] == OK
    assert statuses["原生弹窗"] == OK


def test_empty_whitelist_fails_in_remote_mode(tmp_path: Path):
    project = _project(tmp_path)
    config = _config(tmp_path / "state", project, allowed_open_ids=set())

    report = collect_checks(
        config,
        project,
        health=True,
        mode="remote",
        hook_projects=[str(project)],
        autostart_enabled=True,
    )

    assert _statuses(report)["白名单"] == FAIL
    assert report.exit_code == 1


def test_empty_whitelist_warns_in_local_mode(tmp_path: Path):
    project = _project(tmp_path)
    config = _config(tmp_path / "state", project, allowed_open_ids=set())

    report = collect_checks(
        config,
        project,
        health=True,
        mode="local",
        autostart_enabled=True,
    )

    assert _statuses(report)["白名单"] == WARN
    assert report.exit_code == 0


def test_missing_credentials_fails(tmp_path: Path):
    project = _project(tmp_path)
    config = _config(tmp_path / "state", project, app_id="")

    report = collect_checks(
        config,
        project,
        health=True,
        mode="local",
        autostart_enabled=True,
    )

    assert report.exit_code == 1
    assert _statuses(report)["凭证"] == FAIL


def test_unbound_project_fails(tmp_path: Path):
    project = _project(tmp_path)
    config = _config(tmp_path / "state", project, project_chats={})

    report = collect_checks(
        config,
        project,
        health=True,
        mode="local",
        autostart_enabled=True,
    )

    assert _statuses(report)["群绑定"] == FAIL


def test_serve_down_fails(tmp_path: Path):
    project = _project(tmp_path)
    config = _config(tmp_path / "state", project)

    report = collect_checks(
        config,
        project,
        health=False,
        mode="local",
        autostart_enabled=True,
    )

    assert _statuses(report)["serve"] == FAIL


def test_remote_without_hooks_or_mcp_fails(tmp_path: Path):
    project = _project(tmp_path)
    (project / ".mcp.json").unlink()
    config = _config(tmp_path / "state", project)

    report = collect_checks(
        config,
        project,
        health=True,
        mode="remote",
        hook_projects=[],
        autostart_enabled=True,
    )

    statuses = _statuses(report)
    assert statuses["hooks"] == FAIL
    assert statuses["MCP"] == FAIL
    assert report.exit_code == 1


def test_local_mode_skips_hook_checks(tmp_path: Path):
    project = _project(tmp_path)
    config = _config(tmp_path / "state", project)

    report = collect_checks(
        config,
        project,
        health=True,
        mode="local",
        hook_projects=[],
        autostart_enabled=True,
    )

    statuses = _statuses(report)
    assert "hooks" not in statuses
    assert statuses["模式"] == WARN
    assert "远程模式未开启" in report.verdict()


def test_unclean_exit_warns(tmp_path: Path, monkeypatch):
    project = _project(tmp_path)
    state = tmp_path / "state"
    serve_status.write_running(state, pid=999999)
    monkeypatch.setattr(serve_status, "pid_alive", lambda pid: False)
    config = _config(state, project)

    report = collect_checks(
        config,
        project,
        health=True,
        mode="local",
        autostart_enabled=True,
    )

    assert _statuses(report)["上次退出"] == WARN
    assert report.exit_code == 0


def test_clean_previous_exit_is_ok(tmp_path: Path):
    project = _project(tmp_path)
    state = tmp_path / "state"
    serve_status.write_running(state, pid=1)
    serve_status.write_stopped(state, "shutdown", clean=True)
    config = _config(state, project)

    report = collect_checks(
        config,
        project,
        health=True,
        mode="local",
        autostart_enabled=True,
    )

    assert _statuses(report)["上次退出"] == OK


def test_probe_reports_unsupported_platform(tmp_path: Path, monkeypatch):
    project = _project(tmp_path)
    config = _config(tmp_path / "state", project)
    monkeypatch.setattr("bridge.doctor.autostart_mod.available", lambda: False)

    report = collect_checks(config, project, health=True, mode="local")

    autostart_check = next(
        check for check in report.checks if check.name == "autostart"
    )
    assert autostart_check.status == WARN
    assert "仅 Windows" in autostart_check.detail


def test_autostart_off_warns(tmp_path: Path):
    project = _project(tmp_path)
    config = _config(tmp_path / "state", project)

    report = collect_checks(
        config,
        project,
        health=True,
        mode="local",
        autostart_enabled=False,
    )

    assert _statuses(report)["autostart"] == WARN


def test_recent_send_failure_warns(tmp_path: Path):
    project = _project(tmp_path)
    state = tmp_path / "state"
    state.mkdir()
    (state / "events.jsonl").write_text(
        json.dumps(
            {"type": "send_failed", "error": "timeout", "ts": time.time()}
        )
        + "\n",
        encoding="utf-8",
    )
    config = _config(state, project)

    report = collect_checks(
        config,
        project,
        health=True,
        mode="local",
        autostart_enabled=True,
    )

    assert _statuses(report)["发送失败"] == WARN


def test_old_send_failure_is_ignored(tmp_path: Path):
    project = _project(tmp_path)
    state = tmp_path / "state"
    state.mkdir()
    (state / "events.jsonl").write_text(
        json.dumps({"type": "send_failed", "error": "old", "ts": 0})
        + "\n",
        encoding="utf-8",
    )
    config = _config(state, project)

    report = collect_checks(
        config,
        project,
        health=True,
        mode="local",
        autostart_enabled=True,
    )

    assert _statuses(report)["发送失败"] == OK


def test_json_output_shape(tmp_path: Path):
    project = _project(tmp_path)
    config = _config(tmp_path / "state", project)

    report = collect_checks(
        config,
        project,
        health=True,
        mode="remote",
        hook_projects=[str(project)],
        autostart_enabled=True,
    )

    payload = report.to_json()
    assert isinstance(payload, list)
    assert all(set(item) == {"name", "status", "detail"} for item in payload)
    assert "可以离开电脑" in report.render()
