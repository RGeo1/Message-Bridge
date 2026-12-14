import os
from pathlib import Path

import pytest

from bridge.main import acquire_single_instance_lock


def test_lock_is_exclusive_for_a_live_pid(tmp_path: Path):
    lock = acquire_single_instance_lock(tmp_path)
    assert lock.read_text(encoding="utf-8") == str(os.getpid())
    with pytest.raises(SystemExit):
        acquire_single_instance_lock(tmp_path)


def test_stale_lock_is_replaced(tmp_path: Path):
    state = tmp_path / "state"
    state.mkdir()
    lock = state / "bridge.lock"
    lock.write_text("999999", encoding="utf-8")

    acquired = acquire_single_instance_lock(state)

    assert acquired.read_text(encoding="utf-8") == str(os.getpid())
