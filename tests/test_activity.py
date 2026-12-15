import bridge.activity as activity


def test_non_windows_returns_none(monkeypatch):
    monkeypatch.setattr(activity.os, "name", "posix")
    assert activity.seconds_since_last_input() is None


def test_windows_probe_result_is_passed_through(monkeypatch):
    monkeypatch.setattr(activity.os, "name", "nt")
    monkeypatch.setattr(activity, "_windows_idle_seconds", lambda: 12.5)
    assert activity.seconds_since_last_input() == 12.5


def test_probe_errors_return_none(monkeypatch):
    monkeypatch.setattr(activity.os, "name", "nt")

    def boom():
        raise OSError("no api")

    monkeypatch.setattr(activity, "_windows_idle_seconds", boom)
    assert activity.seconds_since_last_input() is None
