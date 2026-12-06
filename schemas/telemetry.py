"""Remove recognizable credentials from trace payloads before sending or storing them."""
import re
from typing import Any

SENSITIVE_KEYS = re.compile(
    r"^(?:authorization|proxy[_-]?authorization|(?:set[_-]?)?cookie|password|passwd|pwd|"
    r"(?:[\w-]+[_-])?(?:api[_-]?key|access[_-]?token|refresh[_-]?token|token|"
    r"client[_-]?secret|jwt[_-]?secret|secret[_-]?key|private[_-]?key|dsn)|secret)$", re.I,
)
INLINE = re.compile(
    r"\b(?:bearer|basic)\s+[A-Za-z0-9._~+/=-]+|"
    r"\b(?:sk-(?:proj-)?|gsk_|gh[pousr]_|github_pat_)[A-Za-z0-9_-]{8,}|"
    r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
    re.I | re.S,
)
ASSIGNMENT = re.compile(
    r"""(["']?(?:[\w-]*[_-])?(?:authorization|password|passwd|pwd|token|api[_-]?key|secret|dsn)["']?\s*[:=]\s*)"""
    r"""(?:"[^"]*"|'[^']*'|[^&;\s,}]+)""", re.I,
)
USERINFO = re.compile(r"([\w+.-]+://)[^\s/@]+:[^\s/@]+@")


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): "[REDACTED]" if SENSITIVE_KEYS.fullmatch(str(key)) else redact(item)
                for key, item in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str):
        value = INLINE.sub("[REDACTED]", value)
        value = USERINFO.sub(r"\1[REDACTED]@", value)
        return ASSIGNMENT.sub(r"\1[REDACTED]", value)
    return value
