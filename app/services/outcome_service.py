from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from app.services.market_data_service import get_candles
from app.services.signal_service import DIRECTION_BUY, DIRECTION_NEUTRAL, DIRECTION_SELL, SignalNotFoundError, get_signal_by_id


OUTCOME_OPEN = "OPEN"
OUTCOME_TP1_HIT = "TP1_HIT"
OUTCOME_TP2_HIT = "TP2_HIT"
OUTCOME_SL_HIT = "SL_HIT"
OUTCOME_STOP_LOSS_HIT = "STOP_LOSS_HIT"
OUTCOME_EXPIRED = "EXPIRED"
OUTCOME_INVALIDATED = "INVALIDATED"
OUTCOME_CANCELLED = "CANCELLED"
OUTCOME_NO_TRADE = "NO_TRADE"

_OUTCOME_STORE: dict[str, dict[str, Any]] = {}


class OutcomeNotFoundError(ValueError):
    pass


class OutcomeValidationError(ValueError):
    pass


def default_outcome_status_for_signal(signal: dict[str, Any]) -> str:
    direction = _direction(signal)
    status = str(signal.get("status") or "").upper()
    if direction == DIRECTION_NEUTRAL or status == OUTCOME_NO_TRADE:
        return OUTCOME_NO_TRADE
    return OUTCOME_OPEN


def get_tracked_outcomes() -> list[dict[str, Any]]:
    return list(_OUTCOME_STORE.values())


def get_tracked_outcome(signal_id: str) -> dict[str, Any]:
    try:
        return _OUTCOME_STORE[signal_id]
    except KeyError as exc:
        raise OutcomeNotFoundError(f"Outcome for signal '{signal_id}' was not found.") from exc


def evaluate_signal_outcome(
    signal: dict[str, Any],
    current_price: Optional[float] = None,
    track: bool = True,
) -> dict[str, Any]:
    normalized_signal = _normalize_signal(signal)
    evaluated_price = _resolve_current_price(normalized_signal, current_price)
    outcome_status = _evaluate_status(normalized_signal, evaluated_price)
    outcome = _build_outcome(normalized_signal, evaluated_price, outcome_status)

    if track:
        _OUTCOME_STORE[outcome["signal_id"]] = outcome

    return outcome


def evaluate_signal_payload(payload: Any) -> dict[str, Any]:
    signal_payload = _extract_signal_payload(payload)
    current_price = getattr(payload, "current_price", None)
    if current_price is None:
        extra = getattr(payload, "__pydantic_extra__", None) or {}
        current_price = extra.get("current_price")

    if "current_price" in signal_payload:
        signal_payload = {key: value for key, value in signal_payload.items() if key != "current_price"}

    return evaluate_signal_outcome(signal_payload, current_price=current_price)


def _extract_signal_payload(payload: Any) -> dict[str, Any]:
    if getattr(payload, "signal", None) is not None:
        return payload.signal

    if getattr(payload, "signal_id", None):
        return get_signal_by_id(payload.signal_id)

    body = payload.model_dump(exclude_none=True)
    extra = getattr(payload, "__pydantic_extra__", None) or {}
    full_payload = {**body, **extra}
    full_payload.pop("signal", None)

    signal_fields = {"signal_id", "pair", "timeframe", "direction", "entry", "stop_loss", "take_profit_1", "take_profit_2"}
    if signal_fields & set(full_payload):
        return full_payload

    raise OutcomeValidationError("Request must include either signal_id or a full signal payload.")


def _normalize_signal(signal: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(signal, dict):
        raise OutcomeValidationError("Signal payload must be an object.")
    if not signal.get("signal_id"):
        raise OutcomeValidationError("Signal payload must include signal_id.")
    if not signal.get("pair"):
        raise OutcomeValidationError("Signal payload must include pair.")
    if not signal.get("timeframe"):
        raise OutcomeValidationError("Signal payload must include timeframe.")

    return {
        **signal,
        "direction": _direction(signal),
        "entry": _number_or_none(signal.get("entry")),
        "stop_loss": _number_or_none(signal.get("stop_loss")),
        "take_profit_1": _number_or_none(signal.get("take_profit_1")),
        "take_profit_2": _number_or_none(signal.get("take_profit_2")),
    }


def _resolve_current_price(signal: dict[str, Any], current_price: Optional[float]) -> Optional[float]:
    provided_price = _number_or_none(current_price)
    if provided_price is not None:
        return provided_price

    candle = get_candles(pair=signal["pair"], timeframe=signal["timeframe"], limit=1)[-1]
    return _number_or_none(candle.get("close"))


def _evaluate_status(signal: dict[str, Any], current_price: Optional[float]) -> str:
    direction = _direction(signal)
    if direction == DIRECTION_NEUTRAL or str(signal.get("status") or "").upper() == OUTCOME_NO_TRADE:
        return OUTCOME_NO_TRADE
    if current_price is None:
        return OUTCOME_OPEN

    stop_loss = signal.get("stop_loss")
    take_profit_1 = signal.get("take_profit_1")
    take_profit_2 = signal.get("take_profit_2")

    if direction == DIRECTION_BUY:
        if take_profit_2 is not None and current_price >= take_profit_2:
            return OUTCOME_TP2_HIT
        if take_profit_1 is not None and current_price >= take_profit_1:
            return OUTCOME_TP1_HIT
        if stop_loss is not None and current_price <= stop_loss:
            return OUTCOME_STOP_LOSS_HIT
        return OUTCOME_OPEN

    if direction == DIRECTION_SELL:
        if take_profit_2 is not None and current_price <= take_profit_2:
            return OUTCOME_TP2_HIT
        if take_profit_1 is not None and current_price <= take_profit_1:
            return OUTCOME_TP1_HIT
        if stop_loss is not None and current_price >= stop_loss:
            return OUTCOME_STOP_LOSS_HIT
        return OUTCOME_OPEN

    return OUTCOME_NO_TRADE


def _build_outcome(signal: dict[str, Any], current_price: Optional[float], outcome_status: str) -> dict[str, Any]:
    return {
        "signal_id": signal["signal_id"],
        "pair": str(signal["pair"]).upper(),
        "timeframe": signal["timeframe"],
        "direction": _direction(signal),
        "entry": signal.get("entry"),
        "stop_loss": signal.get("stop_loss"),
        "take_profit_1": signal.get("take_profit_1"),
        "take_profit_2": signal.get("take_profit_2"),
        "created_at": signal.get("created_at") or signal.get("calculated_timestamp") or datetime.now(timezone.utc).isoformat(),
        "expires_at": signal.get("expires_at"),
        "current_price": current_price,
        "outcome_status": outcome_status,
    }


def _direction(signal: dict[str, Any]) -> str:
    direction = str(signal.get("direction") or "").upper()
    if direction in {DIRECTION_BUY, DIRECTION_SELL, DIRECTION_NEUTRAL}:
        return direction
    strength = str(signal.get("signal_strength") or "").upper()
    if "BUY" in strength:
        return DIRECTION_BUY
    if "SELL" in strength:
        return DIRECTION_SELL
    return DIRECTION_NEUTRAL


def _number_or_none(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
