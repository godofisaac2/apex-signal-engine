from __future__ import annotations

import re
from typing import Any


SECRET_KEYS = {"metaapi_token", "auth-token", "token", "authorization", "api_key", "apikey", "password", "secret"}
JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
HEADER_RE = re.compile(r"(?i)(auth-token|authorization|api[_-]?key|password|secret|token)(['\"]?\s*[:=]\s*['\"]?)([^'\"\s,}]+)")


def redact_secret(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: "<redacted>" if str(key).lower() in SECRET_KEYS else redact_secret(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact_secret(item) for item in value]
    if not isinstance(value, str):
        return value
    return redact_text(value)


def redact_text(text: str) -> str:
    text = JWT_RE.sub(lambda match: f"{match.group(0)[:3]}...<redacted>...{match.group(0)[-3:]}", str(text))
    return HEADER_RE.sub(lambda match: f"{match.group(1)}{match.group(2)}<redacted>", text)
