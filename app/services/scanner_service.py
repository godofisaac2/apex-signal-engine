from __future__ import annotations

from typing import Any

from app.services.market_data_service import SUPPORTED_PAIRS
from app.services.signal_service import DIRECTION_BUY, DIRECTION_SELL, get_signal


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

    opportunities = [
        _scanner_item(signal)
        for signal in signal_data
        if _matches_filters(signal, normalized_direction, confidence_threshold)
    ]
    opportunities.sort(key=lambda item: (item["confidence"], item["pair"]), reverse=True)

    return {
        "timeframe": timeframe,
        "direction": normalized_direction,
        "min_confidence": min_confidence,
        "count": len(opportunities),
        "opportunities": opportunities,
    }


def _get_timeframe_signals(timeframe: str) -> list[dict[str, Any]]:
    return [get_signal(pair=pair, timeframe=timeframe) for pair in SUPPORTED_PAIRS]


def _scanner_item(signal: dict[str, Any]) -> dict[str, Any]:
    return {
        "pair": signal["pair"],
        "direction": signal["direction"],
        "confidence": signal["confidence"],
        "signal_strength": signal["signal_strength"],
        "price": signal["price"],
        "risk_level": _risk_level(signal),
        "status": signal["status"],
    }


def _matches_filters(
    signal: dict[str, Any],
    direction: str | None,
    min_confidence: float | None,
) -> bool:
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


def _validate_min_confidence(min_confidence: int | None) -> float | None:
    if min_confidence is None:
        return None
    if min_confidence < 0 or min_confidence > 100:
        raise ScannerValidationError("min_confidence must be an integer between 0 and 100.")
    return min_confidence / 100


def _risk_level(signal: dict[str, Any]) -> str:
    if signal["status"] == "NO_TRADE":
        return "HIGH"
    if signal["risk_reward"] is None:
        return "HIGH"
    if signal["risk_reward"] >= 2 and signal["confidence"] >= 0.8:
        return "LOW"
    if signal["risk_reward"] >= 1.5 and signal["confidence"] >= 0.6:
        return "MEDIUM"
    return "HIGH"
