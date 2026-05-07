from __future__ import annotations

from typing import Any

import pandas as pd

from app.core.config import settings
from app.services.data_providers import ApexCandleUnavailableError, MarketDataValidationError
from app.services.data_providers.base import normalize_pair, validate_timeframe
from app.services.indicator_service import calculate_indicators
from app.services.market_data_service import (
    MIN_CANDLES_PER_SERIES,
    SUPPORTED_TIMEFRAMES,
    candle_freshness_status,
    get_candles,
    get_supported_pairs,
)
from app.services import signal_quality_service as quality
from app.services.signal_tradability_service import assess_signal_tradability
from app.services.timeframe_roles import TIMEFRAME_ROLES, add_timeframe_role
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
    freshness = candle_freshness_status(candles, timeframe)
    if freshness["stale"]:
        return build_data_unavailable_signal(
            pair=pair,
            timeframe=timeframe,
            error=freshness["message"],
            stale=True,
            freshness=freshness,
        )
    indicators = calculate_indicators(pd.DataFrame(candles), include_dataframe=True)
    technical_summary = classify_technical_summary(indicators)
    indicators.pop("dataframe", None)

    return build_signal(
        pair=pair.upper(),
        timeframe=timeframe,
        indicators=indicators,
        technical_summary=technical_summary,
        freshness=freshness,
    )


def build_data_unavailable_signal(
    pair: str,
    timeframe: str,
    error: str,
    stale: bool = False,
    freshness: dict[str, Any] | None = None,
) -> dict[str, Any]:
    normalized_pair = pair.replace("/", "").replace("_", "").upper()
    freshness = freshness or {}
    reason = f"Candle data stale: {error}" if stale else f"Candle data unavailable from Apex provider: {error}"
    status_suffix = "DATA_STALE" if stale else "DATA_UNAVAILABLE"
    return add_timeframe_role({
        "signal_id": f"{normalized_pair}-{timeframe}-{status_suffix}",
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
        "xau_spread_points": None,
        "spread_unit": _spread_unit(pair),
        "normalized_spread": None,
        "spread_status": "UNKNOWN",
        "price_reconciliation_status": "UNKNOWN",
        "price_deviation_pips": None,
        "price_reconciliation_warning": reason,
        "tradable": False,
        "price_source": None,
        "broker_tick": False,
        "quote_time": None,
        "broker_time": None,
        "quote_age_seconds": None,
        "quote_fresh": None,
        "market_open": None,
        "quote_status": None,
        "quote_reason": None,
        "quote_error_type": None,
        "data_available": False,
        "data_status": status_suffix,
        "generated_at": freshness.get("latest_candle_timestamp"),
        "candle_timestamp": freshness.get("latest_candle_timestamp"),
        "latest_candle_timestamp": freshness.get("latest_candle_timestamp"),
        "candle_age_seconds": freshness.get("candle_age_seconds"),
        "freshness_threshold_seconds": freshness.get("freshness_threshold_seconds"),
        "candle_fresh": False,
        "stale_analysis": bool(stale),
        "analysis_fresh": False,
    }, timeframe)


def build_signal(
    pair: str,
    timeframe: str,
    indicators: dict[str, Any],
    technical_summary: dict[str, Any],
    freshness: dict[str, Any] | None = None,
) -> dict[str, Any]:
    freshness = freshness or {}
    price = indicators["latest_close"]
    atr = indicators["atr"]
    overall_summary = technical_summary["overall_summary"]
    direction = _direction_from_summary(overall_summary)
    status = _status_from_summary(overall_summary)

    trade_levels = quality.calculate_trade_levels(
        direction=direction,
        price=price,
        atr=atr,
        precision=quality.price_precision(pair),
    )
    tradability = assess_signal_tradability(
        pair=pair,
        timeframe=timeframe,
        entry=trade_levels["entry"],
    )
    quality_profile = quality.build_signal_quality_profile(
        overall_summary=overall_summary,
        technical_summary=technical_summary,
        indicators=indicators,
        status=status,
        direction=direction,
        data_available=True,
        trade_levels=trade_levels,
        tradability=tradability,
    )
    confidence = quality_profile["confidence"]
    scoring_breakdown = _build_scoring_breakdown(
        technical_summary,
        trade_levels,
        conflict_penalty=-quality_profile["conflict_penalty"],
    )
    warnings = _build_warnings(status, overall_summary, confidence, indicators, trade_levels)
    warnings.extend(quality_profile["warnings"])

    signal = add_timeframe_role({
        "signal_id": _build_signal_id(pair, timeframe, indicators["calculated_timestamp"]),
        "pair": pair,
        "timeframe": timeframe,
        "generated_at": indicators["calculated_timestamp"],
        "candle_timestamp": indicators["calculated_timestamp"],
        "latest_candle_timestamp": indicators["calculated_timestamp"],
        "candle_age_seconds": freshness.get("candle_age_seconds"),
        "freshness_threshold_seconds": freshness.get("freshness_threshold_seconds"),
        "candle_fresh": freshness.get("fresh", True),
        "stale_analysis": freshness.get("stale", False),
        "analysis_fresh": not freshness.get("stale", False),
        "data_status": "LIVE_OR_RECENT",
        "price": price,
        "direction": direction,
        "signal_strength": overall_summary,
        "confidence": confidence,
        "entry": trade_levels["entry"],
        "stop_loss": trade_levels["stop_loss"],
        "take_profit_1": trade_levels["take_profit_1"],
        "take_profit_2": trade_levels["take_profit_2"],
        "risk_reward": trade_levels["risk_reward"],
        "risk_reward_tp1": trade_levels.get("risk_reward_tp1"),
        "risk_reward_tp2": trade_levels.get("risk_reward_tp2"),
        "risk_reward_target": trade_levels.get("risk_reward_target"),
        "reasons": _flatten_reasons(technical_summary["reasons"]),
        "invalidation": _build_invalidation(direction, trade_levels["stop_loss"]),
        "status": status,
        "outcome_status": _default_outcome_status(status),
        "scoring_breakdown": scoring_breakdown,
        "quality_grade": quality_profile["quality_grade"],
        "publish_eligible": quality_profile["publish_eligible"],
        "qa_status": quality_profile["qa_status"],
        "conflict_count": quality_profile["conflict_count"],
        "severe_conflict": quality_profile["severe_conflict"],
        "late_entry_warning": quality_profile["late_entry_warning"],
        "confidence_band": quality_profile["confidence_band"],
        "publish_blockers": quality_profile["publish_blockers"],
        "warnings": _unique_messages(warnings),
        **tradability,
        "data_available": True,
    }, timeframe)
    return signal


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
        .replace(" ", "")
        .replace(".", "")
    )
    return f"{pair}-{timeframe}-{normalized_timestamp}"


def _price_precision(pair: str) -> int:
    return quality.price_precision(pair)


def _spread_unit(pair: str) -> str:
    return "points" if "XAU" in str(pair).upper().replace("/", "").replace("_", "") else "pips"
