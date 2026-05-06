from __future__ import annotations

from typing import Any


TIMEFRAME_ROLES = {
    "primary_setup": "1h",
    "bias_filter": "4h",
    "entry_confirmation": "15m",
    "macro_context": "1d",
}

_ROLE_BY_TIMEFRAME = {
    "1h": "primary_setup",
    "H1": "primary_setup",
    "4h": "bias_filter",
    "H4": "bias_filter",
    "15m": "entry_confirmation",
    "M15": "entry_confirmation",
    "1d": "macro_context",
    "D1": "macro_context",
    "5m": "precision_scalping_disabled",
    "M5": "precision_scalping_disabled",
}


def timeframe_role(timeframe: str) -> str:
    return _ROLE_BY_TIMEFRAME.get(str(timeframe or "").strip(), "supporting_context")


def add_timeframe_role(payload: dict[str, Any], timeframe: str | None = None) -> dict[str, Any]:
    out = dict(payload or {})
    tf = timeframe or out.get("timeframe")
    out["timeframe_role"] = timeframe_role(tf)
    out["primary_setup_timeframe"] = TIMEFRAME_ROLES["primary_setup"]
    out["bias_timeframe"] = TIMEFRAME_ROLES["bias_filter"]
    out["entry_confirmation_timeframe"] = TIMEFRAME_ROLES["entry_confirmation"]
    return out
