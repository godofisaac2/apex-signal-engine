from __future__ import annotations

from typing import Any

from app.services.timeframe_roles import TIMEFRAME_ROLES


def build_final_trade_decision(
    signal: dict[str, Any],
    mtf_signals: dict[str, dict[str, Any]] | None = None,
    primary_timeframe: str = "1h",
    allow_unavailable_mtf_confirmation: bool = False,
) -> dict[str, Any]:
    mtf = {_tf_key(k): canonical_trade_signal(v) for k, v in (mtf_signals or {}).items()}
    base_signal = canonical_trade_signal(signal)
    primary_candidate = base_signal if _tf_key(base_signal.get("timeframe")) == _tf_key(primary_timeframe) else (mtf.get("1h") or mtf.get("H1") or base_signal)
    primary_signal = canonical_trade_signal(primary_candidate)
    if not primary_signal.get("entry") and base_signal.get("entry"):
        primary_signal.update({k: base_signal.get(k) for k in ("entry", "stop_loss", "take_profit_1", "take_profit_2", "risk_reward")})
    direction = str(primary_signal.get("direction") or base_signal.get("direction") or "").upper()
    confidence = float(primary_signal.get("confidence") or 0)
    qa = str(primary_signal.get("qa_status") or "").upper()
    price_source = str(primary_signal.get("price_source") or primary_signal.get("quote_status") or "").upper()
    quote_status = str(primary_signal.get("quote_status") or primary_signal.get("price_source") or "").upper()
    quote_fresh = bool(primary_signal.get("quote_fresh", True))
    spread = str(primary_signal.get("spread_status") or "").upper()
    reconciliation = str(primary_signal.get("price_reconciliation_status") or "").upper()
    broker_tick = bool(primary_signal.get("broker_tick"))
    publish_eligible = bool(primary_signal.get("publish_eligible", False))
    data_available = bool(primary_signal.get("data_available", True))
    stale_analysis = bool(primary_signal.get("stale_analysis", False))
    late = bool(primary_signal.get("late_entry_warning", False))
    severe = bool(primary_signal.get("severe_conflict", False))
    plan_valid = all(_level(primary_signal, key) for key in ("entry", "stop_loss", "take_profit_1"))

    blocking = []
    risks = []
    confirmations = []
    if direction not in {"BUY", "SELL"}:
        blocking.append("Signal is neutral or no-trade.")
    if not plan_valid:
        blocking.append("Execution plan is incomplete.")
    if not broker_tick or price_source != "BROKER_LIVE" or quote_status != "BROKER_LIVE" or not quote_fresh:
        blocking.append("Broker live quote is unavailable.")
    if spread and spread != "NORMAL":
        blocking.append(f"Spread status is {spread}.")
    if reconciliation and reconciliation != "PASS":
        blocking.append(f"Price reconciliation status is {reconciliation}.")
    if late:
        blocking.append("Late-entry warning is active.")
    if severe:
        blocking.append("Severe conflict detected.")
    if qa != "PASS":
        risks.append(f"QA status is {qa or 'UNKNOWN'}.")
    if confidence < 80:
        risks.append(f"Confidence {confidence:.0f}% is below 80%.")
    if not publish_eligible:
        risks.append("Signal is not publish eligible.")

    h4_alignment = _alignment(direction, mtf.get("4h"))
    d1_alignment = _alignment(direction, mtf.get("1d"))
    m15_alignment = _entry_alignment(direction, mtf.get("15m"))
    h4_opposes = h4_alignment == "opposing"
    d1_opposes = d1_alignment == "opposing"
    m15_opposes = m15_alignment == "opposing"
    mtf_unavailable = h4_alignment == "unavailable" or m15_alignment == "unavailable"
    if h4_opposes:
        blocking.append("4h bias opposes the primary signal.")
    if d1_opposes:
        blocking.append("1d context opposes the primary signal.")
    if m15_opposes:
        risks.append("15m entry timeframe is not confirming yet.")
    if mtf_unavailable:
        risks.append("MTF confirmation data is unavailable.")

    alignment = _alignment_score(direction, [mtf.get("15m"), primary_signal, mtf.get("4h"), mtf.get("1d")])
    if direction in {"BUY", "SELL"}:
        confirmations.append(f"Primary {primary_timeframe} direction is {direction}.")
    if broker_tick:
        confirmations.append("Broker live quote is available.")

    if not data_available or stale_analysis:
        blocking.append("Signal analysis data is stale or unavailable.")
    if direction not in {"BUY", "SELL"} or not plan_valid or not data_available or stale_analysis:
        verdict = "NO_TRADE"
    elif not broker_tick or price_source != "BROKER_LIVE" or quote_status != "BROKER_LIVE" or not quote_fresh or spread not in {"", "NORMAL", "ACCEPTABLE"} or reconciliation not in {"", "PASS"}:
        verdict = "BROKER_BLOCKED"
    elif late:
        verdict = "LATE_ENTRY"
    elif severe or h4_opposes or d1_opposes:
        verdict = "MTF_CONFLICT"
    elif confidence >= 80 and qa == "PASS" and publish_eligible and not m15_opposes and (not mtf_unavailable or allow_unavailable_mtf_confirmation):
        verdict = "TRADE_READY"
    elif m15_opposes:
        verdict = "WAIT_FOR_ENTRY"
    elif confidence >= 70 or qa == "PASS":
        verdict = "MANUAL_REVIEW"
    else:
        verdict = "WAIT_FOR_ENTRY"

    return {
        "final_verdict": verdict,
        "recommended_action": _action(verdict),
        "timeframe_roles": dict(TIMEFRAME_ROLES),
        "mtf_confirmation": {
            "primary_signal": {**_compact_signal(primary_signal), "timeframe": "1h"},
            "bias_filter": {"timeframe": "4h", "direction": _direction(mtf.get("4h")), "alignment": h4_alignment},
            "entry_confirmation": {"timeframe": "15m", "direction": _direction(mtf.get("15m")), "alignment": m15_alignment},
            "macro_context": {"timeframe": "1d", "direction": _direction(mtf.get("1d")), "alignment": d1_alignment},
        },
        "primary_timeframe": TIMEFRAME_ROLES["primary_setup"],
        "bias_timeframe": "4h",
        "entry_timeframe": "15m",
        "alignment_score": alignment,
        "confirmation_reasons": confirmations,
        "blocking_reasons": blocking,
        "risk_notes": risks,
        "is_trade_ready": verdict == "TRADE_READY",
        "is_demo_executable": verdict == "TRADE_READY" and broker_tick,
    }


def canonical_trade_signal(signal: dict[str, Any] | None) -> dict[str, Any]:
    raw = signal or {}
    tradability = raw.get("tradability") if isinstance(raw.get("tradability"), dict) else {}
    price = raw.get("price") if isinstance(raw.get("price"), dict) else {}
    levels = raw.get("trade_levels") if isinstance(raw.get("trade_levels"), dict) else {}
    summary = str(raw.get("overall_summary") or raw.get("summary") or raw.get("signal_strength") or "").upper()
    direction = str(raw.get("direction") or _direction_from_summary(summary) or "").upper()
    return {
        "pair": raw.get("pair") or raw.get("symbol"),
        "timeframe": raw.get("timeframe") or "1h",
        "direction": direction,
        "confidence": _number(raw.get("confidence", raw.get("primary_signal_confidence", 0))),
        "qa_status": raw.get("qa_status") or raw.get("primary_signal_qa_status") or "REVIEW",
        "publish_eligible": bool(raw.get("publish_eligible", False)),
        "status": raw.get("status"),
        "entry": _first_number(raw.get("entry"), levels.get("entry"), price.get("entry"), raw.get("latest_close")),
        "stop_loss": _first_number(raw.get("stop_loss"), raw.get("suggested_sl"), levels.get("stop_loss"), price.get("stop_loss")),
        "take_profit_1": _first_number(raw.get("take_profit_1"), raw.get("take_profit"), levels.get("take_profit_1"), price.get("take_profit_1")),
        "take_profit_2": _first_number(raw.get("take_profit_2"), levels.get("take_profit_2"), price.get("take_profit_2")),
        "risk_reward": raw.get("risk_reward") or raw.get("rr") or levels.get("risk_reward"),
        "broker_tick": bool(raw.get("broker_tick", tradability.get("broker_tick", False))),
        "price_source": raw.get("price_source") or tradability.get("price_source"),
        "quote_status": raw.get("quote_status") or raw.get("price_source") or tradability.get("price_source"),
        "quote_fresh": bool(raw.get("quote_fresh", True)),
        "spread_status": raw.get("spread_status") or tradability.get("spread_status"),
        "price_reconciliation_status": raw.get("price_reconciliation_status") or tradability.get("price_reconciliation_status"),
        "severe_conflict": bool(raw.get("severe_conflict", False)),
        "late_entry_warning": bool(raw.get("late_entry_warning", False)),
        "conflict_count": int(raw.get("conflict_count", 0) or 0),
        "data_available": bool(raw.get("data_available", True)),
        "stale_analysis": bool(raw.get("stale_analysis", False)),
    }


def _direction_from_summary(summary: str) -> str:
    if "BUY" in summary:
        return "BUY"
    if "SELL" in summary:
        return "SELL"
    return "NEUTRAL"


def _tf_key(tf: str) -> str:
    value = str(tf or "").lower()
    return {"h1": "1h", "m15": "15m", "h4": "4h", "d1": "1d"}.get(value, value)


def _first_number(*values):
    for value in values:
        number = _number(value)
        if number:
            return number
    return None


def _number(value) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _level(signal: dict[str, Any], key: str) -> bool:
    try:
        return float(signal.get(key) or 0) != 0
    except (TypeError, ValueError):
        return False


def _direction(signal: dict[str, Any] | None) -> str:
    return str((signal or {}).get("direction") or (signal or {}).get("overall_summary") or "").upper()


def _compact_signal(signal: dict[str, Any] | None) -> dict[str, Any]:
    row = signal or {}
    return {
        "pair": row.get("pair"),
        "timeframe": row.get("timeframe") or "1h",
        "direction": _direction(row),
        "confidence": row.get("confidence") or row.get("primary_signal_confidence"),
        "qa_status": row.get("qa_status") or row.get("primary_signal_qa_status"),
        "publish_eligible": bool(row.get("publish_eligible")),
    }


def _alignment(direction: str, other: dict[str, Any] | None) -> str:
    if not other or other.get("data_available") is False or str(other.get("status") or "").upper() == "DATA_UNAVAILABLE":
        return "unavailable"
    other_direction = _direction(other)
    if other_direction not in {"BUY", "SELL"}:
        return "neutral"
    return "opposing" if _opposes(direction, other) else "aligned"


def _entry_alignment(direction: str, other: dict[str, Any] | None) -> str:
    base = _alignment(direction, other)
    return "confirmed" if base == "aligned" else base


def _opposes(direction: str, other: dict[str, Any] | None) -> bool:
    other_dir = _direction(other)
    return (direction == "BUY" and "SELL" in other_dir) or (direction == "SELL" and "BUY" in other_dir)


def _alignment_score(direction: str, rows: list[dict[str, Any] | None]) -> int:
    rows = [r for r in rows if r]
    if not rows or direction not in {"BUY", "SELL"}:
        return 0
    score = 0
    for row in rows:
        if _opposes(direction, row):
            continue
        score += 1 if direction in _direction(row) else 0.5
    return int(round((score / len(rows)) * 100))


def _action(verdict: str) -> str:
    return {
        "TRADE_READY": "Demo paper trade may be taken if manual approval is satisfied.",
        "WAIT_FOR_ENTRY": "Wait for entry-timeframe confirmation.",
        "MANUAL_REVIEW": "Review QA and multi-timeframe context manually.",
        "NO_TRADE": "Do not trade this setup.",
        "MTF_CONFLICT": "Stand aside until higher-timeframe conflict clears.",
        "LATE_ENTRY": "Avoid chasing; wait for a fresh entry.",
        "BROKER_BLOCKED": "Do not execute until broker quote, spread and reconciliation are healthy.",
    }.get(verdict, "Review manually.")
