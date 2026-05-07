from __future__ import annotations

from typing import Any

from app.services.market_data_service import get_supported_pairs
from app.services import signal_quality_service as quality
from app.services.signal_history_service import record_signals_history
from app.services.signal_service import DIRECTION_BUY, DIRECTION_SELL, get_signal
from app.services.timeframe_roles import TIMEFRAME_ROLES, add_timeframe_role, timeframe_role


VALID_SCANNER_DIRECTIONS = (DIRECTION_BUY, DIRECTION_SELL)


class ScannerValidationError(ValueError):
    pass


def scan_market(
    timeframe: str = "1h",
    direction: str | None = None,
    min_confidence: int | None = None,
    signals: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    normalized_direction = _validate_direction(direction)
    confidence_threshold = _validate_min_confidence(min_confidence)
    signal_data = signals if signals is not None else _get_timeframe_signals(timeframe)
    if signals is None:
        record_signals_history(signal_data)

    opportunities = [
        _scanner_item(signal)
        for signal in signal_data
        if _matches_filters(signal, normalized_direction, confidence_threshold)
    ]
    opportunities.sort(
        key=lambda item: (
            bool(item["publish_eligible"]),
            item["confidence"],
            _quality_rank(item["quality_grade"]),
            item["pair"],
        ),
        reverse=True,
    )

    return {
        "timeframe": timeframe,
        "timeframe_role": timeframe_role(timeframe),
        "primary_setup_timeframe": TIMEFRAME_ROLES["primary_setup"],
        "bias_timeframe": TIMEFRAME_ROLES["bias_filter"],
        "entry_confirmation_timeframe": TIMEFRAME_ROLES["entry_confirmation"],
        "timeframe_roles": dict(TIMEFRAME_ROLES),
        "direction": normalized_direction,
        "min_confidence": min_confidence,
        "count": len(opportunities),
        "opportunities": opportunities,
    }


def _get_timeframe_signals(timeframe: str) -> list[dict[str, Any]]:
    return [get_signal(pair=pair, timeframe=timeframe) for pair in get_supported_pairs()]


def _scanner_item(signal: dict[str, Any]) -> dict[str, Any]:
    return add_timeframe_role({
        "pair": signal["pair"],
        "direction": signal["direction"],
        "confidence": signal["confidence"],
        "signal_strength": signal["signal_strength"],
        "price": signal["price"],
        "entry": signal.get("entry"),
        "stop_loss": signal.get("stop_loss"),
        "take_profit_1": signal.get("take_profit_1"),
        "take_profit_2": signal.get("take_profit_2"),
        "risk_reward": signal.get("risk_reward"),
        "risk_reward_tp1": signal.get("risk_reward_tp1"),
        "risk_reward_tp2": signal.get("risk_reward_tp2"),
        "risk_reward_target": signal.get("risk_reward_target"),
        "risk_level": _risk_level(signal),
        "status": signal["status"],
        "confidence_band": signal.get("confidence_band", quality.confidence_band(signal["confidence"])),
        "qa_status": signal.get("qa_status", "REVIEW"),
        "publish_eligible": bool(signal.get("publish_eligible", False)),
        "publish_blockers": list(signal.get("publish_blockers", [])),
        "conflict_count": int(signal.get("conflict_count", 0)),
        "severe_conflict": bool(signal.get("severe_conflict", False)),
        "late_entry_warning": bool(signal.get("late_entry_warning", False)),
        "spread_status": signal.get("spread_status"),
        "spread_pips": signal.get("spread_pips"),
        "spread_points": signal.get("spread_points"),
        "xau_spread_points": signal.get("xau_spread_points"),
        "spread_unit": signal.get("spread_unit"),
        "normalized_spread": signal.get("normalized_spread"),
        "price_reconciliation_status": signal.get("price_reconciliation_status"),
        "tradable": bool(signal.get("tradable", False)),
        "price_source": signal.get("price_source"),
        "broker_tick": bool(signal.get("broker_tick", False)),
        "quote_fresh": signal.get("quote_fresh"),
        "market_open": signal.get("market_open"),
        "quote_status": signal.get("quote_status"),
        "generated_at": signal.get("generated_at"),
        "candle_timestamp": signal.get("candle_timestamp"),
        "candle_age_seconds": signal.get("candle_age_seconds"),
        "stale_analysis": signal.get("stale_analysis"),
        "data_status": signal.get("data_status"),
        "quality_grade": signal.get("quality_grade", "D"),
        "data_available": bool(signal.get("data_available", True)),
    }, signal.get("timeframe"))


def _matches_filters(
    signal: dict[str, Any],
    direction: str | None,
    min_confidence: int | None,
) -> bool:
    if signal["status"] in {"NO_TRADE", "DATA_UNAVAILABLE"}:
        return False
    if direction is not None and signal["direction"] != direction:
        return False
    if min_confidence is not None and signal["confidence"] < min_confidence:
        return False
    return True


def _validate_direction(direction: str | None) -> str | None:
    if direction is None:
        return None

    normalized_direction = direction.upper()
    if normalized_direction not in VALID_SCANNER_DIRECTIONS:
        valid = ", ".join(VALID_SCANNER_DIRECTIONS)
        raise ScannerValidationError(f"Unsupported scanner direction '{direction}'. Supported directions: {valid}.")
    return normalized_direction


def _validate_min_confidence(min_confidence: int | None) -> int | None:
    if min_confidence is None:
        return None
    if min_confidence < 0 or min_confidence > 100:
        raise ScannerValidationError("min_confidence must be an integer between 0 and 100.")
    return min_confidence


def _risk_level(signal: dict[str, Any]) -> str:
    if signal["status"] == "NO_TRADE":
        return "HIGH"
    if signal["risk_reward"] is None:
        return "HIGH"
    risk_reward = _risk_reward_number(signal["risk_reward"])
    if risk_reward >= 2 and signal["confidence"] >= 80:
        return "LOW"
    if risk_reward >= 1.5 and signal["confidence"] >= 60:
        return "MEDIUM"
    return "HIGH"


def _risk_reward_number(risk_reward: str | float | int | None) -> float:
    if risk_reward is None:
        return 0.0
    if isinstance(risk_reward, (int, float)):
        return float(risk_reward)
    if isinstance(risk_reward, str) and ":" in risk_reward:
        try:
            return float(risk_reward.split(":", 1)[1])
        except ValueError:
            return 0.0
    try:
        return float(risk_reward)
    except (TypeError, ValueError):
        return 0.0




def _quality_rank(quality_grade: str) -> int:
    return {"A+": 5, "A": 4, "B": 3, "C": 2, "D": 1}.get(quality_grade, 0)
