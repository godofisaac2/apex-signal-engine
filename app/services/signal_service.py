from __future__ import annotations

from typing import Any

import pandas as pd

from app.services.indicator_service import calculate_indicators
from app.services.market_data_service import MIN_CANDLES_PER_SERIES, SUPPORTED_PAIRS, SUPPORTED_TIMEFRAMES, get_candles
from app.services.technical_summary_service import (
    SUMMARY_BUY,
    SUMMARY_NEUTRAL,
    SUMMARY_SELL,
    SUMMARY_STRONG_BUY,
    SUMMARY_STRONG_SELL,
    classify_technical_summary,
)


DIRECTION_BUY = "BUY"
DIRECTION_SELL = "SELL"
DIRECTION_NEUTRAL = "NEUTRAL"

STATUS_ACTIVE = "ACTIVE"
STATUS_WATCHLIST = "WATCHLIST"
STATUS_NO_TRADE = "NO_TRADE"

ATR_STOP_MULTIPLIER = 1.5
ATR_TAKE_PROFIT_1_MULTIPLIER = 1.5
ATR_TAKE_PROFIT_2_MULTIPLIER = 3.0


class SignalNotFoundError(ValueError):
    pass


def get_signals() -> list[dict[str, Any]]:
    signals = []
    for pair in SUPPORTED_PAIRS:
        for timeframe in SUPPORTED_TIMEFRAMES:
            signals.append(get_signal(pair=pair, timeframe=timeframe))
    return signals


def get_signal_by_id(signal_id: str) -> dict[str, Any]:
    for signal in get_signals():
        if signal["signal_id"] == signal_id:
            return signal
    raise SignalNotFoundError(f"Signal '{signal_id}' was not found.")


def get_signal(pair: str, timeframe: str) -> dict[str, Any]:
    candles = get_candles(pair=pair, timeframe=timeframe, limit=MIN_CANDLES_PER_SERIES)
    indicators = calculate_indicators(pd.DataFrame(candles))
    technical_summary = classify_technical_summary(indicators)

    return build_signal(
        pair=pair.upper(),
        timeframe=timeframe,
        indicators=indicators,
        technical_summary=technical_summary,
    )


def build_signal(
    pair: str,
    timeframe: str,
    indicators: dict[str, Any],
    technical_summary: dict[str, Any],
) -> dict[str, Any]:
    price = indicators["latest_close"]
    atr = indicators["atr"]
    overall_summary = technical_summary["overall_summary"]
    direction = _direction_from_summary(overall_summary)
    status = _status_from_summary(overall_summary)

    trade_levels = _calculate_trade_levels(
        direction=direction,
        price=price,
        atr=atr,
        precision=_price_precision(pair),
    )

    return {
        "signal_id": _build_signal_id(pair, timeframe, indicators["calculated_timestamp"]),
        "pair": pair,
        "timeframe": timeframe,
        "price": price,
        "direction": direction,
        "signal_strength": overall_summary,
        "confidence": _confidence_from_summary(overall_summary),
        "entry": trade_levels["entry"],
        "stop_loss": trade_levels["stop_loss"],
        "take_profit_1": trade_levels["take_profit_1"],
        "take_profit_2": trade_levels["take_profit_2"],
        "risk_reward": trade_levels["risk_reward"],
        "reasons": _flatten_reasons(technical_summary["reasons"]),
        "invalidation": _build_invalidation(direction, trade_levels["stop_loss"]),
        "status": status,
    }


def _calculate_trade_levels(
    direction: str,
    price: float | None,
    atr: float | None,
    precision: int,
) -> dict[str, float | None]:
    if direction == DIRECTION_NEUTRAL or price is None or atr is None or atr <= 0:
        return {
            "entry": None,
            "stop_loss": None,
            "take_profit_1": None,
            "take_profit_2": None,
            "risk_reward": None,
        }

    stop_distance = atr * ATR_STOP_MULTIPLIER
    take_profit_1_distance = atr * ATR_TAKE_PROFIT_1_MULTIPLIER
    take_profit_2_distance = atr * ATR_TAKE_PROFIT_2_MULTIPLIER

    if direction == DIRECTION_BUY:
        stop_loss = price - stop_distance
        take_profit_1 = price + take_profit_1_distance
        take_profit_2 = price + take_profit_2_distance
        risk = price - stop_loss
        reward = take_profit_2 - price
    else:
        stop_loss = price + stop_distance
        take_profit_1 = price - take_profit_1_distance
        take_profit_2 = price - take_profit_2_distance
        risk = stop_loss - price
        reward = price - take_profit_2

    return {
        "entry": round(price, precision),
        "stop_loss": round(stop_loss, precision),
        "take_profit_1": round(take_profit_1, precision),
        "take_profit_2": round(take_profit_2, precision),
        "risk_reward": round(reward / risk, 2),
    }


def _direction_from_summary(summary: str) -> str:
    if summary in {SUMMARY_STRONG_BUY, SUMMARY_BUY}:
        return DIRECTION_BUY
    if summary in {SUMMARY_STRONG_SELL, SUMMARY_SELL}:
        return DIRECTION_SELL
    return DIRECTION_NEUTRAL


def _status_from_summary(summary: str) -> str:
    if summary in {SUMMARY_STRONG_BUY, SUMMARY_STRONG_SELL}:
        return STATUS_ACTIVE
    if summary in {SUMMARY_BUY, SUMMARY_SELL}:
        return STATUS_WATCHLIST
    return STATUS_NO_TRADE


def _confidence_from_summary(summary: str) -> float:
    confidence_by_summary = {
        SUMMARY_STRONG_BUY: 0.85,
        SUMMARY_STRONG_SELL: 0.85,
        SUMMARY_BUY: 0.65,
        SUMMARY_SELL: 0.65,
        SUMMARY_NEUTRAL: 0.5,
    }
    return confidence_by_summary[summary]


def _flatten_reasons(reasons: dict[str, list[str]]) -> list[str]:
    flattened = []
    for reason_group in ("moving_average", "indicators", "overall"):
        flattened.extend(reasons.get(reason_group, []))
    return flattened


def _build_invalidation(direction: str, stop_loss: float | None) -> str:
    if direction == DIRECTION_BUY:
        return f"Signal invalidates if price closes below stop loss at {stop_loss}."
    if direction == DIRECTION_SELL:
        return f"Signal invalidates if price closes above stop loss at {stop_loss}."
    return "No trade while technical summary remains neutral."


def _build_signal_id(pair: str, timeframe: str, calculated_timestamp: str) -> str:
    normalized_timestamp = (
        calculated_timestamp.replace("-", "")
        .replace(":", "")
        .replace("+", "")
        .replace("T", "")
    )
    return f"{pair}-{timeframe}-{normalized_timestamp}"


def _price_precision(pair: str) -> int:
    if pair == "XAUUSD":
        return 2
    if pair.endswith("JPY"):
        return 3
    return 5
