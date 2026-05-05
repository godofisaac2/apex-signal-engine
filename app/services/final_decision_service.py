from __future__ import annotations

from typing import Any


def build_final_trade_decision(signal: dict[str, Any], mtf_signals: dict[str, dict[str, Any]] | None = None, primary_timeframe: str = "1h") -> dict[str, Any]:
    mtf = mtf_signals or {}
    direction = str(signal.get("direction") or "").upper()
    confidence = float(signal.get("confidence") or signal.get("primary_signal_confidence") or 0)
    qa = str(signal.get("qa_status") or signal.get("primary_signal_qa_status") or "").upper()
    price_source = str(signal.get("price_source") or signal.get("tradability", {}).get("price_source") or "").upper()
    spread = str(signal.get("spread_status") or signal.get("tradability", {}).get("spread_status") or "").upper()
    reconciliation = str(signal.get("price_reconciliation_status") or signal.get("tradability", {}).get("price_reconciliation_status") or "").upper()
    broker_tick = bool(signal.get("broker_tick", signal.get("tradability", {}).get("broker_tick", False)))
    publish_eligible = bool(signal.get("publish_eligible", False))
    late = bool(signal.get("late_entry_warning", False))
    severe = bool(signal.get("severe_conflict", False))
    plan_valid = all(_level(signal, key) for key in ("entry", "stop_loss", "take_profit_1")) or bool(signal.get("tradability"))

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

    h4_opposes = _opposes(direction, mtf.get("4h"))
    d1_opposes = _opposes(direction, mtf.get("1d"))
    m15_opposes = _opposes(direction, mtf.get("15m"))
    if h4_opposes:
        blocking.append("4h bias opposes the primary signal.")
    if d1_opposes:
        blocking.append("1d context opposes the primary signal.")
    if m15_opposes:
        risks.append("15m entry timeframe is not confirming yet.")

    alignment = _alignment_score(direction, [mtf.get("15m"), signal, mtf.get("4h"), mtf.get("1d")])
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
        "primary_timeframe": primary_timeframe,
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
