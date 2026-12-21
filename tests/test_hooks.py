import argparse
import io
import json
from pathlib import Path

import bridge.hook as hook_module
import bridge.main as main_module
from bridge.config import Config
from bridge.hooks_install import apply_mode, install, status, uninstall
from bridge.hooks_service import HookService
from bridge.mode import load_mode, save_mode


def test_destructive_command_patterns():
    from bridge.hooks_service import is_destructive

    assert is_destructive("git push origin --delete v1")
    assert is_destructive("git push -f origin main")
    assert is_destructive("git reset --hard HEAD~1")
    assert is_destructive("rm -rf build")
    assert is_destructive("rm -fr build")
    assert is_destructive("Remove-Item .\\dist -Recurse -Force")
    assert not is_destructive("git push origin main")
    assert not is_destructive("rm build.txt")


def test_installed_hooks_use_lightweight_entry(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    install(project, state_dir=tmp_path)
    settings = json.loads(
        (project / ".claude" / "settings.json").read_text(encoding="utf-8")
    )
    entries = [
        hook
        for holders in settings["hooks"].values()
        for holder in holders
        if holder.get("_bridge_source")
        for hook in holder.get("hooks", [])
        if hook.get("_bridge_source")
    ]
    assert entries
    assert all(hook["args"][1] == "bridge.hook" for hook in entries)


def test_has_active_local_uses_live_registry(tmp_path: Path, monkeypatch):
    import bridge.peer_session as peer_session
    from types import SimpleNamespace

    service = HookService(
        Config("app", "secret", tmp_path),
        transport=None,
        store=None,
        broker=None,
        progress=None,
        loop=None,
    )
    project = tmp_path / "demo"
    project.mkdir()
    # A stale in-memory entry must not win over the live registry.
    service._sessions["s1"] = SimpleNamespace(
        host=SimpleNamespace(project_dir=project)
    )
    monkeypatch.setattr(peer_session, "list_sessions", lambda p: [])
    assert service.has_active_local(project) is False

    monkeypatch.setattr(
        peer_session, "list_sessions", lambda p: [{"pid": 1, "sessionId": "x"}]
    )
    assert service.has_active_local(str(project)) is True


def test_has_active_local_falls_back_to_memory(tmp_path: Path, monkeypatch):
    import bridge.peer_session as peer_session
    from types import SimpleNamespace

    service = HookService(
        Config("app", "secret", tmp_path),
        transport=None,
        store=None,
        broker=None,
        progress=None,
        loop=None,
    )
    project = tmp_path / "demo"
    project.mkdir()

    def broken(project):
        raise peer_session.PeerError("registry missing")

    monkeypatch.setattr(peer_session, "list_sessions", broken)
    assert service.has_active_local(project) is False
    service._sessions["s1"] = SimpleNamespace(
        host=SimpleNamespace(project_dir=project)
    )
    assert service.has_active_local(project) is True


def test_hooks_install_status_uninstall(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    user_hook = {
        "matcher": "Bash",
        "hooks": [{"type": "command", "command": "echo user"}],
    }
    settings_dir = project / ".claude"
    settings_dir.mkdir()
    (settings_dir / "settings.json").write_text(
        json.dumps({"hooks": {"PreToolUse": [user_hook]}, "theme": "dark"}),
        encoding="utf-8",
    )

    install(project, state_dir=tmp_path)
    settings = json.loads((settings_dir / "settings.json").read_text(encoding="utf-8"))
    entries = settings["hooks"]["PreToolUse"]
    assert user_hook in entries
    assert any(entry.get("_bridge_source") == "feishu-bridge" for entry in entries)
    assert "bridge" in settings["enabledMcpjsonServers"]
    assert "permissions" not in settings
    assert any(
        entry.get("_bridge_source") == "feishu-bridge"
        for entry in settings["hooks"]["UserPromptSubmit"]
    )
    assert (project / ".mcp.json").is_file()

    apply_mode(tmp_path, "remote")
    settings = json.loads((settings_dir / "settings.json").read_text(encoding="utf-8"))
    assert "AskUserQuestion" in settings["permissions"]["deny"]

    apply_mode(tmp_path, "local")
    settings = json.loads((settings_dir / "settings.json").read_text(encoding="utf-8"))
    assert "permissions" not in settings
    assert status(project) == {
        "project": str(project.resolve()),
        "hooks": "true",
        "mcp": "true",
    }

    uninstall(project, state_dir=tmp_path)
    settings = json.loads((settings_dir / "settings.json").read_text(encoding="utf-8"))
    assert settings["hooks"]["PreToolUse"] == [user_hook]
    assert "bridge" not in settings.get("enabledMcpjsonServers", [])
    assert "permissions" not in settings
    mcp = json.loads((project / ".mcp.json").read_text(encoding="utf-8"))
    assert "bridge" not in mcp.get("mcpServers", {})
    assert status(project)["hooks"] == "false"


def test_hook_cli_maps_pretooluse_allow(monkeypatch, capsys):
    class FakeConfig:
        hook_timeout_s = 1800

    monkeypatch.setattr(hook_module, "load_config", lambda cwd: FakeConfig())
    monkeypatch.setattr(hook_module, "load_mode", lambda state_dir: "remote")
    monkeypatch.setattr(
        hook_module,
        "control_request",
        lambda *args, **kwargs: (
            200,
            {"action": "allow", "reason": "approved"},
        ),
    )
    monkeypatch.setattr(
        hook_module.sys,
        "stdin",
        io.StringIO(
            json.dumps(
                {
                    "hook_event_name": "PreToolUse",
                    "tool_name": "Bash",
                    "tool_input": {},
                }
            )
        ),
    )

    assert hook_module.main(["pretooluse"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["hookSpecificOutput"]["permissionDecision"] == "allow"
    assert output["hookSpecificOutput"]["permissionDecisionReason"] == "approved"


def test_hook_cli_falls_back_when_bridge_missing(monkeypatch, capsys):
    class FakeConfig:
        hook_timeout_s = 1800

    def missing(*args, **kwargs):
        raise SystemExit("no control")

    monkeypatch.setattr(hook_module, "load_config", lambda cwd: FakeConfig())
    monkeypatch.setattr(hook_module, "control_request", missing)
    monkeypatch.setattr(
        hook_module.sys,
        "stdin",
        io.StringIO(json.dumps({"hook_event_name": "PreToolUse"})),
    )

    assert hook_module.main(["pretooluse"]) == 0
    assert capsys.readouterr().out == ""


def test_hook_service_respects_auto_mode():
    service = HookService(
        Config("app", "secret", Path(".")),
        transport=None,  # type: ignore[arg-type]
        store=None,  # type: ignore[arg-type]
        broker=None,  # type: ignore[arg-type]
        progress=None,  # type: ignore[arg-type]
        loop=None,
    )

    for mode in ("auto", "bypassPermissions", "dontAsk"):
        assert service.handle(
            "PreToolUse",
            {"tool_name": "Bash", "permission_mode": mode},
        )["action"] == "fallback"

    assert service.handle(
        "PreToolUse",
        {"tool_name": "Write", "permission_mode": "acceptEdits"},
    )["action"] == "fallback"


def test_hook_cli_local_mode_skips_bridge(monkeypatch, capsys):
    class FakeConfig:
        hook_timeout_s = 1800

    def fail(*args, **kwargs):
        raise AssertionError("bridge must not be called in local mode")

    monkeypatch.setattr(hook_module, "load_config", lambda cwd: FakeConfig())
    monkeypatch.setattr(hook_module, "load_mode", lambda state_dir: "local")
    monkeypatch.setattr(hook_module, "control_request", fail)
    monkeypatch.setattr(
        hook_module.sys,
        "stdin",
        io.StringIO(json.dumps({"hook_event_name": "PreToolUse"})),
    )

    assert hook_module.main(["pretooluse"]) == 0
    assert capsys.readouterr().out == ""


def test_remote_on_off_switches_mode(tmp_path: Path, monkeypatch):
    state = tmp_path / "state"
    project = tmp_path / "project"
    project.mkdir()
    config = Config(
        "app", "secret", state, project_chats={str(project): "oc_1"}
    )
    monkeypatch.setattr(main_module, "default_state_dir", lambda: state)
    monkeypatch.setattr(main_module, "load_config", lambda path: config)
    monkeypatch.setattr(
        main_module, "list_hook_projects", lambda state_dir: [str(project)]
    )
    monkeypatch.setattr(main_module, "apply_hook_mode", lambda state_dir, mode: None)
    monkeypatch.setattr(main_module, "ensure_serve", lambda config: True)

    assert (
        main_module.cmd_remote(
            argparse.Namespace(action="on", project=str(project))
        )
        == 0
    )
    assert load_mode(state) == "remote"

    assert (
        main_module.cmd_remote(
            argparse.Namespace(action="off", project=str(project))
        )
        == 0
    )
    assert load_mode(state) == "local"


def test_mode_roundtrip(tmp_path: Path):
    assert load_mode(tmp_path) == "local"
    save_mode(tmp_path, "remote")
    assert load_mode(tmp_path) == "remote"
    save_mode(tmp_path, "local")
    assert load_mode(tmp_path) == "local"


def test_hook_service_requires_explicit_project_mapping(tmp_path: Path):
    unbound = tmp_path / "unbound"
    unbound.mkdir()
    service = HookService(
        Config(
            "app",
            "secret",
            tmp_path,
            default_chat_id="oc_default",
        ),
        transport=None,  # type: ignore[arg-type]
        store=None,  # type: ignore[arg-type]
        broker=None,  # type: ignore[arg-type]
        progress=None,  # type: ignore[arg-type]
        loop=None,
    )

    assert service.handle(
        "UserPromptSubmit",
        {"cwd": str(unbound), "session_id": "s1"},
    )["action"] == "fallback"
    assert service.handle(
        "PreToolUse",
        {"cwd": str(unbound), "tool_name": "Bash", "session_id": "s1"},
    )["action"] == "fallback"


def test_hook_service_user_prompt_submit_injects_context(tmp_path: Path):
    project = tmp_path / "demo"
    project.mkdir()
    service = HookService(
        Config(
            "app",
            "secret",
            tmp_path,
            project_chats={str(project): "oc_1"},
        ),
        transport=None,  # type: ignore[arg-type]
        store=None,  # type: ignore[arg-type]
        broker=None,  # type: ignore[arg-type]
        progress=None,  # type: ignore[arg-type]
        loop=None,
    )

    result = service.handle(
        "UserPromptSubmit",
        {"cwd": str(project), "session_id": "s1"},
    )

    assert "mcp__bridge__ask_user" in result["additionalContext"]


def test_hook_service_special_tools():
    service = HookService(
        Config("app", "secret", Path(".")),
        transport=None,  # type: ignore[arg-type]
        store=None,  # type: ignore[arg-type]
        broker=None,  # type: ignore[arg-type]
        progress=None,  # type: ignore[arg-type]
        loop=None,
    )

    redirect = service.handle("PreToolUse", {"tool_name": "AskUserQuestion"})
    assert redirect["action"] == "deny"
    assert "mcp__bridge__ask_user" in redirect["reason"]

    assert service.handle("PreToolUse", {"tool_name": "mcp__bridge__ask_user"})[
        "action"
    ] == "allow"
    assert service.handle("PreToolUse", {"tool_name": "Read"})["action"] == "fallback"
