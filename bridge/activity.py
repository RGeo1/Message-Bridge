"""Detect how long the local user has been idle (keyboard/mouse).

Used by progress reporting: when the user is actively typing at the computer,
phone progress cards are suppressed. On non-Windows platforms this returns
None, which callers treat as "away".
"""

from __future__ import annotations

import os


def _windows_idle_seconds() -> float | None:
    import ctypes
    from ctypes import wintypes

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("dwTime", wintypes.DWORD),
        ]

    info = LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(info)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return None
    ticks = ctypes.windll.kernel32.GetTickCount64() & 0xFFFFFFFF
    # dwTime is a 32-bit tick count; the mask handles the 49-day wrap.
    elapsed_ms = (ticks - info.dwTime) & 0xFFFFFFFF
    return max(0.0, elapsed_ms / 1000.0)


def seconds_since_last_input() -> float | None:
    """Seconds since the last local keyboard/mouse input, or None if unknown."""
    if os.name != "nt":
        return None
    try:
        return _windows_idle_seconds()
    except Exception:  # never let activity probing break a session
        return None
