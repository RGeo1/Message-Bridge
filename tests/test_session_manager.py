import pytest

from bridge.session_manager import validate_permission_mode


def test_valid_permission_mode_is_returned():
    assert validate_permission_mode("plan") == "plan"
    assert validate_permission_mode("default") == "default"


def test_unknown_permission_mode_is_rejected():
    with pytest.raises(ValueError):
        validate_permission_mode("root")
