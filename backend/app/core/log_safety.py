"""Small, conservative redaction helpers for structured operational logs."""
from __future__ import annotations

import re


_CREDENTIAL_URL = re.compile(r"(?i)(?:postgres(?:ql)?|mysql|mssql)://[^\s@/]+@")
_BEARER = re.compile(r"(?i)bearer\s+[^\s,;]+")
_ASSIGNMENT = re.compile(r"(?i)(password|token|secret|api[_-]?key)=([^\s,;]+)")
_PROVIDER_TOKEN = re.compile(r"(?i)\b(?:xox[baprs]-[a-z0-9-]+|(?:ntn_|secret_)[a-z0-9_-]+)\b")


def safe_error(value: object, *, limit: int = 256) -> str:
    """Return a bounded error message with common secret forms removed."""
    message = str(value)
    message = _CREDENTIAL_URL.sub("<redacted-url-auth>@", message)
    message = _BEARER.sub("Bearer <redacted>", message)
    message = _ASSIGNMENT.sub(r"\1=<redacted>", message)
    message = _PROVIDER_TOKEN.sub("<redacted-provider-token>", message)
    return message[:limit]

