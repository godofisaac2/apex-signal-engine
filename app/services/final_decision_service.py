from __future__ import annotations

from typing import Any

from app.services.timeframe_roles import TIMEFRAME_ROLES


def build_final_trade_decision(signal: dict[str, Any], mtf_signals: dict[str, dict[str, Any]] | None = None, primary_timeframe: str = "1h") -> dict[str, Any]:
    mtf = mtf_signals or {}
    primary_signal = mtf.get("1h") or mtf.get("H1") or signal
    direction = str(primary_signal.get("direction") or signal.get("direction") or "").upper()
    confidence = float(primary_signal.get("confidence") or primary_signal.get("primary_signal_confidence") or 0)
    qa = str(primary_signal.get("qa_status") or primary_signal.get("primary_signal_qa_status") or "").upper()
    price_source = str(primary_signal.get("price_source") or primary_signal.get("tradability", {}).get("price_source") or signal.get("price_source") or signal.get("tradability", {}).get("price_source") or "").upper()
    spread = str(primary_signal.get("spread_status") or primary_signal.get("tradability", {}).get("spread_status") or signal.get("spread_status") or signal.get("tradability", {}).get("spread_status") or "").upper()
    reconciliation = str(primary_signal.get("price_reconciliation_status") or primary_signal.get("tradability", {}).get("price_reconciliation_status") or signal.get("price_reconciliation_status") or signal.get("tradability", {}).get("price_reconciliation_status") or "").upper()
    broker_tick = bool(primary_signal.get("broker_tick", signal.get("broker_tick", primary_signal.get("tradability", {}).get("broker_tick", signal.get("tradability", {}).get("broker_tick", False)))))
    publish_eligible = bool(primary_signal.get("publish_eligible", signal.get("publish_eligible", False)))
    late = bool(primary_signal.get("late_entry_warning", signal.get("late_entry_warning", False)))
    severe = bool(primary_signal.get("severe_conflict", signal.get("severe_conflict", False)))
    plan_valid = all(_level(primary_signal, key) for key in ("entry", "stop_loss", "take_profit_1")) or bool(primary_signal.get("tradability") or signal.get("tradability"))

    blocking = []
    risks = []
    confirmations = []
    if direction not in {"BUY", "SELL"}:
        blocking.append("Signal is neutral or no-trade.")
    if not plan_valid:
        blocking.append("Execution plan is incomplete.")
    if not broker_tick or price_source != "BROKER_LIVE":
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
    if h4_opposes:
        blocking.append("4h bias opposes the primary signal.")
    if d1_opposes:
        blocking.append("1d context opposes the primary signal.")
    if m15_opposes:
        risks.append("15m entry timeframe is not confirming yet.")

    alignment = _alignment_score(direction, [mtf.get("15m"), primary_signal, mtf.get("4h"), mtf.get("1d")])
    if direction in {"BUY", "SELL"}:
        confirmations.append(f"Primary {primary_timeframe} direction is {direction}.")
    if broker_tick:
        confirmations.append("Broker live quote is available.")

    if direction not in {"BUY", "SELL"} or not plan_valid:
        verdict = "NO_TRADE"
    elif not broker_tick or price_source != "BROKER_LIVE" or spread not in {"", "NORMAL"} or reconciliation not in {"", "PASS"}:
        verdict = "BROKER_BLOCKED"
    elif late:
        verdict = "LATE_ENTRY"
    elif severe or h4_opposes or d1_opposes:
        verdict = "MTF_CONFLICT"
    elif confidence >= 80 and qa == "PASS" and publish_eligible and not m15_opposes:
        verdict = "TRADE_READY"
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
