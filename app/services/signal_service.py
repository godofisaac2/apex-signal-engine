from __future__ import annotations

from typing import Any

import pandas as pd

from app.core.config import settings
from app.services.data_providers import ApexCandleUnavailableError, MarketDataValidationError
from app.services.data_providers.base import normalize_pair, validate_timeframe
from app.services.indicator_service import calculate_indicators
from app.services.market_data_service import MIN_CANDLES_PER_SERIES, SUPPORTED_TIMEFRAMES, get_candles, get_supported_pairs
from app.services import signal_quality_service as quality
from app.services.signal_tradability_service import assess_signal_tradability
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
STATUS_DATA_UNAVAILABLE = "DATA_UNAVAILABLE"

ATR_STOP_MULTIPLIER = 1.5
ATR_TAKE_PROFIT_1_MULTIPLIER = 1.5
ATR_TAKE_PROFIT_2_MULTIPLIER = 3.0


class SignalNotFoundError(ValueError):
    pass


def get_signals(
    pair: str | None = None,
    timeframe: str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    signals = []
    pairs = [normalize_pair(pair)] if pair else get_supported_pairs()
    timeframes = [timeframe] if timeframe else list(SUPPORTED_TIMEFRAMES)
    for selected_timeframe in timeframes:
        validate_timeframe(selected_timeframe)
    candle_cache: dict[tuple[str, str, int], list[dict[str, str | float]]] = {}
    for selected_pair in pairs:
        for selected_timeframe in timeframes:
            signals.append(
                get_signal(
                    pair=selected_pair,
                    timeframe=selected_timeframe,
                    limit=limit,
                    candle_cache=candle_cache,
                )
            )
    return signals


def get_signal_by_id(signal_id: str) -> dict[str, Any]:
    for signal in get_signals():
        if signal["signal_id"] == signal_id:
            return signal
    raise SignalNotFoundError(f"Signal '{signal_id}' was not found.")


def get_signal(
    pair: str,
    timeframe: str,
    limit: int | None = None,
    candle_cache: dict[tuple[str, str, int], list[dict[str, str | float]]] | None = None,
) -> dict[str, Any]:
    candle_limit = limit or MIN_CANDLES_PER_SERIES
    try:
        cache_key = (normalize_pair(pair), timeframe, candle_limit)
        if candle_cache is not None and cache_key in candle_cache:
            candles = candle_cache[cache_key]
        else:
            candles = get_candles(pair=pair, timeframe=timeframe, limit=candle_limit)
            if candle_cache is not None:
                candle_cache[cache_key] = candles
    except ApexCandleUnavailableError as exc:
        return build_data_unavailable_signal(pair=pair, timeframe=timeframe, error=exc.message)
    except MarketDataValidationError as exc:
        if str(settings.market_data_mode or "").lower() == "apex_http":
            return build_data_unavailable_signal(pair=pair, timeframe=timeframe, error=str(exc))
        raise
    indicators = calculate_indicators(pd.DataFrame(candles), include_dataframe=True)
    technical_summary = classify_technical_summary(indicators)
    indicators.pop("dataframe", None)

    return build_signal(
        pair=pair.upper(),
        timeframe=timeframe,
        indicators=indicators,
        technical_summary=technical_summary,
    )


def build_data_unavailable_signal(pair: str, timeframe: str, error: str) -> dict[str, Any]:
    normalized_pair = pair.replace("/", "").replace("_", "").upper()
    reason = f"Candle data unavailable from Apex provider: {error}"
    return {
        "signal_id": f"{normalized_pair}-{timeframe}-DATA_UNAVAILABLE",
        "pair": normalized_pair,
        "timeframe": timeframe,
        "price": None,
        "direction": DIRECTION_NEUTRAL,
        "signal_strength": "NO_DATA",
        "confidence": 0,
        "entry": None,
        "stop_loss": None,
        "take_profit_1": None,
        "take_profit_2": None,
        "risk_reward": None,
        "reason": [reason],
        "reasons": [reason],
        "invalidation": "No trade: candle data is unavailable.",
        "status": STATUS_DATA_UNAVAILABLE,
        "outcome_status": "NO_TRADE",
        "scoring_breakdown": {
            "trend_score": 0,
            "moving_average_score": 0,
            "indicator_score": 0,
            "momentum_score": 0,
            "volatility_quality_score": 0,
            "risk_reward_score": 0,
            "conflict_penalty": 0,
            "combined_score": 0,
        },
        "quality_grade": "D",
        "publish_eligible": False,
        "qa_status": "FAIL",
        "conflict_count": 0,
        "severe_conflict": True,
        "late_entry_warning": False,
        "confidence_band": "AVOID",
        "publish_blockers": ["Data unavailable from Apex candle provider."],
        "warnings": [reason],
        "live_bid": None,
        "live_ask": None,
        "live_mid": None,
        "spread": None,
        "spread_pips": None,
        "spread_points": None,
        "spread_unit": _spread_unit(pair),
        "normalized_spread": None,
        "spread_status": "UNKNOWN",
        "price_reconciliation_status": "UNKNOWN",
        "price_deviation_pips": None,
        "price_reconciliation_warning": reason,
        "tradable": False,
        "data_available": False,
    }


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
    qa_analysis = quality.analyze_signal_quality(direction, technical_summary, indicators)
    scoring_breakdown = _build_scoring_breakdown(
        technical_summary,
        trade_levels,
        conflict_penalty=-qa_analysis["conflict_penalty"],
    )
    confidence = quality.calibrated_confidence(overall_summary, technical_summary, status, qa_analysis)
    qa_status = quality.qa_status(status, confidence, qa_analysis)
    tradability = assess_signal_tradability(
        pair=pair,
        timeframe=timeframe,
        entry=trade_levels["entry"],
    )
    publish_blockers = quality.publish_blockers(
        status=status,
        confidence=confidence,
        data_available=True,
        severe_conflict=qa_analysis["severe_conflict"],
        qa_status_value=qa_status,
        trade_levels=trade_levels,
        tradability=tradability,
    )
    warnings = _build_warnings(status, overall_summary, confidence, indicators, trade_levels)
    warnings.extend(qa_analysis["warnings"])

    signal = {
        "signal_id": _build_signal_id(pair, timeframe, indicators["calculated_timestamp"]),
        "pair": pair,
        "timeframe": timeframe,
        "price": price,
        "direction": direction,
        "signal_strength": overall_summary,
        "confidence": confidence,
        "entry": trade_levels["entry"],
        "stop_loss": trade_levels["stop_loss"],
        "take_profit_1": trade_levels["take_profit_1"],
        "take_profit_2": trade_levels["take_profit_2"],
        "risk_reward": trade_levels["risk_reward"],
        "reasons": _flatten_reasons(technical_summary["reasons"]),
        "invalidation": _build_invalidation(direction, trade_levels["stop_loss"]),
        "status": status,
        "outcome_status": _default_outcome_status(status),
        "scoring_breakdown": scoring_breakdown,
        "quality_grade": quality.quality_grade(confidence, status),
        "publish_eligible": not publish_blockers,
        "qa_status": qa_status,
        "conflict_count": qa_analysis["conflict_count"],
        "severe_conflict": qa_analysis["severe_conflict"],
        "late_entry_warning": qa_analysis["late_entry_warning"],
        "confidence_band": quality.confidence_band(confidence),
        "publish_blockers": publish_blockers,
        "warnings": _unique_messages(warnings),
        **tradability,
        "data_available": True,
    }
    return signal


def _calculate_trade_levels(
    direction: str,
    price: float | None,
    atr: float | None,
    precision: int,
) -> dict[str, float | str | None]:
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
        "risk_reward": f"1:{round(reward / risk, 1)}",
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


def _default_outcome_status(status: str) -> str:
    return "NO_TRADE" if status == STATUS_NO_TRADE else "OPEN"


def _build_scoring_breakdown(
    technical_summary: dict[str, Any],
    trade_levels: dict[str, float | str | None],
    conflict_penalty: int = 0,
) -> dict[str, int]:
    technical_breakdown = technical_summary.get("scoring_breakdown", {})
    risk_reward_score = _risk_reward_score(trade_levels.get("risk_reward"))
    combined_score = int(technical_breakdown.get("combined_score", technical_summary.get("score", 0)))
    return {
        "trend_score": int(technical_breakdown.get("trend_score", 0)),
        "moving_average_score": int(technical_breakdown.get("moving_average_score", 0)),
        "indicator_score": int(technical_breakdown.get("indicator_score", 0)),
        "momentum_score": int(technical_breakdown.get("momentum_score", 0)),
        "volatility_quality_score": int(technical_breakdown.get("volatility_quality_score", 0)),
        "risk_reward_score": risk_reward_score,
        "conflict_penalty": int(conflict_penalty),
        "combined_score": combined_score + risk_reward_score + int(conflict_penalty),
    }


def _risk_reward_score(risk_reward: str | float | int | None) -> int:
    return quality.risk_reward_score(risk_reward)


def _risk_reward_number(risk_reward: str | float | int | None) -> float:
    return quality.risk_reward_number(risk_reward)


def _build_warnings(
    status: str,
    signal_strength: str,
    confidence: int,
    indicators: dict[str, Any],
    trade_levels: dict[str, float | str | None],
) -> list[str]:
    if status == STATUS_NO_TRADE:
        return ["No trade recommended due to neutral confluence."]

    warnings = []
    if confidence >= 80:
        warnings.append("High confidence but monitor spread before entry.")

    rsi = indicators.get("rsi")
    if signal_strength in {SUMMARY_STRONG_BUY, SUMMARY_STRONG_SELL}:
        warnings.append("Momentum is strong; avoid late entry if price has moved far from entry.")
    if rsi is not None and (rsi >= 78 or rsi <= 22):
        warnings.append("RSI is extended; wait for controlled entry rather than chasing price.")
    if _risk_reward_number(trade_levels.get("risk_reward")) < 1.5:
        warnings.append("Risk/reward is below preferred publish threshold.")
    return warnings


def _unique_messages(messages: list[str]) -> list[str]:
    unique = []
    seen = set()
    for message in messages:
        if message not in seen:
            unique.append(message)
            seen.add(message)
    return unique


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


def _spread_unit(pair: str) -> str:
    return "points" if "XAU" in str(pair).upper().replace("/", "").replace("_", "") else "pips"
