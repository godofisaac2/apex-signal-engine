from __future__ import annotations

from typing import Any

from app.services.cache_service import signal_engine_cache
from app.services.data_providers.base import normalize_pair
from app.services.final_decision_service import build_final_trade_decision
from app.services.market_data_service import SUPPORTED_PAIRS, SUPPORTED_TIMEFRAMES
from app.services.technical_summary_service import SUMMARY_NEUTRAL, _direction_from_summary, _get_single_timeframe_summary
from app.services.timeframe_roles import timeframe_role


MATRIX_TIMEFRAMES = ["5m", "15m", "30m", "1h", "4h", "1d"]
MATRIX_TTLS = {"5m": 60, "15m": 120, "30m": 180, "1h": 300, "4h": 900, "1d": 1800}
REQUIRED_DECISION_TIMEFRAMES = {"15m", "1h", "4h", "1d"}


def get_technical_matrix(pair: str) -> dict[str, Any]:
    normalized_pair = normalize_pair(pair)
    rows = []
    warnings = []
    blocking_warnings = []
    source = "cache"
    last_refreshed = None
    max_age = 0.0

    for timeframe in MATRIX_TIMEFRAMES:
        if timeframe not in SUPPORTED_TIMEFRAMES:
            rows.append(_unsupported_row(timeframe))
            warning = {"timeframe": timeframe, "status": "UNSUPPORTED", "message": f"{timeframe} is not supported by the current engine."}
            warnings.append(warning)
            if timeframe in REQUIRED_DECISION_TIMEFRAMES:
                blocking_warnings.append(warning)
            continue
        row, meta = _cached_matrix_row(normalized_pair, timeframe)
        rows.append(row)
        if meta.get("source") != "cache":
            source = "live"
        if meta.get("last_refreshed_at"):
            last_refreshed = meta.get("last_refreshed_at")
        if meta.get("cache_age_seconds") is not None:
            max_age = max(max_age, float(meta.get("cache_age_seconds") or 0))
        if not row.get("data_available"):
            warning = {"timeframe": timeframe, "status": "DATA_UNAVAILABLE", "message": f"{timeframe} data unavailable."}
            warnings.append(warning)
            if timeframe in REQUIRED_DECISION_TIMEFRAMES:
                blocking_warnings.append(warning)

    overall = _overall(rows)
    return {
        "success": True,
        "pair": normalized_pair,
        "display_symbol": _display_symbol(normalized_pair),
        "source": source,
        "last_refreshed_at": last_refreshed,
        "cache_age_seconds": round(max_age, 3),
        "stale": any(row.get("stale") for row in rows),
        "partial": bool(blocking_warnings),
        "warnings": warnings,
        "matrix": rows,
        "overall": overall,
    }


def _cached_matrix_row(pair: str, timeframe: str) -> tuple[dict[str, Any], dict[str, Any]]:
    key = f"{pair}:{timeframe}"
    try:
        summary, meta = signal_engine_cache.get_or_refresh(
            "technical_matrix_row",
            key,
            ttl_seconds=MATRIX_TTLS.get(timeframe, 300),
            throttle_seconds=10,
            loader=lambda: _get_single_timeframe_summary(pair=pair, timeframe=timeframe),
        )
        return _row_from_summary(timeframe, summary, meta), meta
    except Exception as exc:
        return _unavailable_row(timeframe, str(exc)), {
            "source": "live",
            "cache_age_seconds": None,
            "last_refreshed_at": None,
            "stale": False,
        }


def _row_from_summary(timeframe: str, summary: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
    return {
        "timeframe": timeframe,
        "role": timeframe_role(timeframe),
        "summary": summary.get("overall_summary") or SUMMARY_NEUTRAL,
        "moving_average_summary": summary.get("moving_average_summary") or SUMMARY_NEUTRAL,
        "indicator_summary": summary.get("indicator_summary") or SUMMARY_NEUTRAL,
        "confidence": int(summary.get("primary_signal_confidence", summary.get("confidence", 0)) or 0),
        "qa_status": summary.get("primary_signal_qa_status") or summary.get("qa_status") or "REVIEW",
        "publish_eligible": bool(summary.get("publish_eligible", False)),
        "conflict_count": int(summary.get("conflict_count", 0) or 0),
        "severe_conflict": bool(summary.get("severe_conflict", False)),
        "late_entry_warning": bool(summary.get("late_entry_warning", False)),
        "data_available": bool(summary.get("data_available", True)),
        "last_refreshed_at": meta.get("last_refreshed_at"),
        "cache_age_seconds": meta.get("cache_age_seconds"),
        "stale": bool(meta.get("stale", False)),
    }


def _unavailable_row(timeframe: str, error: str) -> dict[str, Any]:
    return {
        "timeframe": timeframe,
        "role": timeframe_role(timeframe),
        "summary": "DATA_UNAVAILABLE",
        "moving_average_summary": "DATA_UNAVAILABLE",
        "indicator_summary": "DATA_UNAVAILABLE",
        "confidence": 0,
        "qa_status": "FAIL",
        "publish_eligible": False,
        "conflict_count": 0,
        "severe_conflict": False,
        "late_entry_warning": False,
        "data_available": False,
        "last_refreshed_at": None,
        "cache_age_seconds": None,
        "stale": False,
        "warning": error,
    }


def _unsupported_row(timeframe: str) -> dict[str, Any]:
    row = _unavailable_row(timeframe, f"{timeframe} unsupported")
    row["summary"] = "DATA_UNAVAILABLE"
    row["unsupported"] = True
    return row


def _overall(rows: list[dict[str, Any]]) -> dict[str, Any]:
    primary = _row(rows, "1h")
    bias = _row(rows, "4h")
    entry = _row(rows, "15m")
    macro = _row(rows, "1d")
    primary_direction = _direction_from_summary(primary.get("summary", SUMMARY_NEUTRAL))
    mtf = {
        "1h": _decision_row(primary),
        "4h": _decision_row(bias),
        "15m": _decision_row(entry),
        "1d": _decision_row(macro),
    }
    decision = build_final_trade_decision(_decision_row(primary), mtf_signals=mtf, primary_timeframe="1h")
    alignment_score = decision.get("alignment_score", 0)
    summary = _weighted_summary(rows)
    confidence = int(round(sum(row.get("confidence", 0) for row in rows if row.get("data_available")) / max(1, len([r for r in rows if r.get("data_available")]))))
    verdict = "NO_TRADE" if primary_direction == "NEUTRAL" else decision.get("final_verdict", "MANUAL_REVIEW")
    if verdict == "BROKER_BLOCKED":
        verdict = "MANUAL_REVIEW"
    return {
        "summary": summary,
        "confidence": confidence,
        "alignment_score": alignment_score,
        "final_verdict": verdict,
        "recommended_action": _recommendation(verdict, bias, entry),
    }


def _decision_row(row: dict[str, Any]) -> dict[str, Any]:
    direction = _direction_from_summary(row.get("summary", SUMMARY_NEUTRAL))
    return {
        "pair": "",
        "timeframe": row.get("timeframe"),
        "direction": direction,
        "confidence": row.get("confidence", 0),
        "qa_status": row.get("qa_status", "REVIEW"),
        "publish_eligible": row.get("publish_eligible", False),
        "broker_tick": True,
        "price_source": "BROKER_LIVE",
        "spread_status": "NORMAL",
        "price_reconciliation_status": "PASS",
        "entry": 1,
        "stop_loss": 1,
        "take_profit_1": 1,
        "data_available": row.get("data_available", False),
    }


def _row(rows: list[dict[str, Any]], timeframe: str) -> dict[str, Any]:
    return next((row for row in rows if row.get("timeframe") == timeframe), _unavailable_row(timeframe, "missing"))


def _weighted_summary(rows: list[dict[str, Any]]) -> str:
    weights = {"5m": 0.5, "15m": 1.0, "1h": 2.5, "4h": 1.5, "1d": 1.0}
    values = {"STRONG_BUY": 2, "BUY": 1, "NEUTRAL": 0, "SELL": -1, "STRONG_SELL": -2}
    score = 0.0
    total = 0.0
    for row in rows:
        if not row.get("data_available"):
            continue
        weight = weights.get(row.get("timeframe"), 0)
        score += values.get(row.get("summary"), 0) * weight
        total += weight
    normalized = score / max(total, 1)
    if normalized >= 1.4:
        return "STRONG_BUY"
    if normalized >= 0.35:
        return "BUY"
    if normalized <= -1.4:
        return "STRONG_SELL"
    if normalized <= -0.35:
        return "SELL"
    return "NEUTRAL"


def _recommendation(verdict: str, bias: dict[str, Any], entry: dict[str, Any]) -> str:
    if verdict == "TRADE_READY":
        return "1H setup is aligned. Confirm execution price and manual approval before acting."
    if bias.get("summary") in {"NEUTRAL", "DATA_UNAVAILABLE"}:
        return "1H setup is active, but 4H is neutral or unavailable. Wait for 15M confirmation before entry."
    if entry.get("summary") in {"NEUTRAL", "DATA_UNAVAILABLE"}:
        return "1H setup is active. Wait for 15M entry confirmation before acting."
    if verdict == "MTF_CONFLICT":
        return "Higher timeframe context conflicts with the 1H setup. Stand aside until alignment improves."
    return "Review the 1H setup with 4H bias and 15M confirmation before acting."


def _display_symbol(pair: str) -> str:
    if len(pair) == 6:
        return f"{pair[:3]}/{pair[3:]}"
    return pair
