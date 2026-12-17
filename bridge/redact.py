"""Outbound content filtering.

The bridge may send summaries, file names, options and short excerpts to
Feishu — never code bodies, diffs or secrets. This module is the enforcement
point; card builders must call it before sending.
"""

from __future__ import annotations

import re

CODE_FENCE = re.compile(r"```.*?```", re.DOTALL)
SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(api[_-]?key|secret|token|password|passwd|bearer|authorization)\b"
    r"\s*[:=]\s*\S+"
)
SECRET_PREFIXES = [
    re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"\bcli_[A-Za-z0-9]{8,}"),
    re.compile(r"\bark-[A-Za-z0-9\-]{8,}"),
    re.compile(r"\bghp_[A-Za-z0-9]{8,}"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{8,}"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{8,}"),
]

DEFAULT_LIMIT = 800


def redact_secrets(text: str | None) -> tuple[str, bool]:
    """Redact secrets only, leaving code and the rest of the text intact."""
    if not text:
        return "", False
    changed = False
    text, count = SECRET_ASSIGNMENT.subn(r"\1=[已脱敏]", text)
    changed = changed or count > 0
    for pattern in SECRET_PREFIXES:
        text, count = pattern.subn("[已脱敏]", text)
        changed = changed or count > 0
    return text, changed


def redact_text(text: str | None, limit: int = DEFAULT_LIMIT) -> tuple[str, bool]:
    """Return (safe_text, changed). `changed` is True when anything was removed."""
    if not text:
        return "", False
    changed = False

    if CODE_FENCE.search(text):
        text = CODE_FENCE.sub("[代码块已省略]", text)
        changed = True

    text, secrets_changed = redact_secrets(text)
    changed = changed or secrets_changed

    text = text.strip()
    if len(text) > limit:
        text = text[:limit].rstrip() + "…（已截断，完整内容见本地会话）"
        changed = True
    return text, changed
