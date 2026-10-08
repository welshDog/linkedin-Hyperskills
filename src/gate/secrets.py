from __future__ import annotations

import re
from typing import List, Tuple

# (kind, pattern). Findings report the kind only, never the matched value,
# so a leaked secret is not copied into the DB, logs, or CLI output.
_PATTERNS: List[Tuple[str, "re.Pattern[str]"]] = [
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("anthropic_key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{10,}")),
    ("openai_style_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}")),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})")),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}")),
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("discord_webhook", re.compile(r"discord(?:app)?\.com/api/webhooks/\d+/[\w\-]+")),
    ("app_password", re.compile(r"\b[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4}\b")),
    (
        "credential_assignment",
        re.compile(r"(?i)\b(?:password|passwd|secret|token|api[_\-]?key)\b\s*[:=]\s*\S{6,}"),
    ),
    (
        "internal_host",
        re.compile(
            r"\b(?:localhost|127\.0\.0\.1|0\.0\.0\.0|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+"
            r"|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+)\b|\b[\w\-.]+\.(?:internal|local|lan)\b"
        ),
    ),
]

# Long mixed-case/digit blobs look like keys. Pure hex (commit SHAs) is allowed.
_BLOB = re.compile(r"\b[A-Za-z0-9+/_\-]{32,}\b")


def _is_key_like(blob: str) -> bool:
    if re.fullmatch(r"[0-9a-fA-F]+", blob):
        return False
    return bool(re.search(r"[A-Z]", blob) and re.search(r"[a-z]", blob) and re.search(r"\d", blob))


def find_secrets(text: str) -> List[str]:
    """Return the distinct kinds of secret-looking content found in `text`."""
    kinds: List[str] = []
    for kind, pattern in _PATTERNS:
        if pattern.search(text) and kind not in kinds:
            kinds.append(kind)
    if any(_is_key_like(m.group(0)) for m in _BLOB.finditer(text)) and "high_entropy_blob" not in kinds:
        kinds.append("high_entropy_blob")
    return kinds


def redact(text: str) -> str:
    """Mask secret-looking content so it can safely go into an LLM prompt."""
    for kind, pattern in _PATTERNS:
        text = pattern.sub(f"[REDACTED:{kind}]", text)
    return _BLOB.sub(lambda m: "[REDACTED:high_entropy_blob]" if _is_key_like(m.group(0)) else m.group(0), text)


__all__ = ["find_secrets", "redact"]
