from __future__ import annotations

from typing import Any

import pandas as pd

from app.core.config import settings
from app.services.data_providers import ApexCandleUnavailableError, MarketDataValidationError
from app.services.data_providers.base import normalize_pair, validate_timeframe
from app.services.indicator_service import calculate_indicators
from app.services.market_data_service import MIN_CANDLES_PER_SERIES, SUPPORTED_TIMEFRAMES, get_candles, get_supported_pairs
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
    qa_analysis = _analyze_signal_quality(direction, technical_summary, indicators)
    scoring_breakdown = _build_scoring_breakdown(
        technical_summary,
        trade_levels,
        conflict_penalty=-qa_analysis["conflict_penalty"],
    )
    confidence = _calibrated_confidence(
        overall_summary=overall_summary,
        technical_summary=technical_summary,
        status=status,
        conflict_penalty=qa_analysis["conflict_penalty"],
        severe_conflict=qa_analysis["severe_conflict"],
        conflict_count=qa_analysis["conflict_count"],
        late_entry_warning=qa_analysis["late_entry_warning"],
    )
    qa_status = _qa_status(status, confidence, qa_analysis)
    tradability = assess_signal_tradability(
        pair=pair,
        timeframe=timeframe,
        entry=trade_levels["entry"],
    )
    publish_blockers = _publish_blockers(
        status=status,
        confidence=confidence,
        data_available=True,
        severe_conflict=qa_analysis["severe_conflict"],
        qa_status=qa_status,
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
        "quality_grade": _quality_grade(confidence, status),
        "publish_eligible": not publish_blockers,
        "qa_status": qa_status,
        "conflict_count": qa_analysis["conflict_count"],
        "severe_conflict": qa_analysis["severe_conflict"],
        "late_entry_warning": qa_analysis["late_entry_warning"],
        "confidence_band": _confidence_band(confidence),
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


def _confidence_from_summary(summary: str, technical_summary: dict[str, Any] | None = None) -> int:
    if technical_summary and isinstance(technical_summary.get("confidence"), int):
        return technical_summary["confidence"]
    confidence_by_summary = {
        SUMMARY_STRONG_BUY: 85,
        SUMMARY_STRONG_SELL: 85,
        SUMMARY_BUY: 65,
        SUMMARY_SELL: 65,
        SUMMARY_NEUTRAL: 50,
    }
    return confidence_by_summary[summary]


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


def _calibrated_confidence(
    overall_summary: str,
    technical_summary: dict[str, Any],
    status: str,
    conflict_penalty: int,
    severe_conflict: bool,
    conflict_count: int,
    late_entry_warning: bool,
) -> int:
    confidence = _confidence_from_summary(overall_summary, technical_summary)
    confidence -= conflict_penalty
    if conflict_count >= 2:
        confidence = min(confidence, 78)
    if severe_conflict:
        confidence = min(confidence, 64)
    if status == STATUS_NO_TRADE:
        confidence = min(confidence, 50)
    return max(0, min(100, int(round(confidence))))


def _analyze_signal_quality(
    direction: str,
    technical_summary: dict[str, Any],
    indicators: dict[str, Any],
) -> dict[str, Any]:
    breakdown = technical_summary.get("scoring_breakdown", {})
    trend_score = int(breakdown.get("trend_score", 0))
    moving_average_score = int(breakdown.get("moving_average_score", 0))
    indicator_score = int(breakdown.get("indicator_score", 0))
    momentum_score = int(breakdown.get("momentum_score", 0))
    volatility_quality_score = int(breakdown.get("volatility_quality_score", 0))

    conflict_count = 0
    severe_conflict = False
    conflict_penalty = 0
    warnings: list[str] = []

    if _opposed(trend_score, moving_average_score) and min(abs(trend_score), abs(moving_average_score)) >= 8:
        conflict_count += 1
        conflict_penalty += 8
        warnings.append("Trend and moving average signals conflict; confidence has been reduced.")

    if _opposed(moving_average_score, indicator_score) and min(abs(moving_average_score), abs(indicator_score)) >= 8:
        conflict_count += 1
        conflict_penalty += 10
        warnings.append("Moving averages and indicators disagree; review signal quality before acting.")
        if abs(moving_average_score) >= 18 and abs(indicator_score) >= 18:
            severe_conflict = True

    if direction != DIRECTION_NEUTRAL and "momentum_score" in breakdown and abs(momentum_score) <= 3:
        conflict_count += 1
        conflict_penalty += 5
        warnings.append("Momentum is flat or weak for the selected trade direction.")

    if direction != DIRECTION_NEUTRAL and "volatility_quality_score" in breakdown and volatility_quality_score <= -6:
        conflict_count += 1
        conflict_penalty += 6
        warnings.append("Volatility quality is unsuitable for a clean trade setup.")

    adx = indicators.get("adx")
    if adx is not None and adx >= 25:
        if direction == DIRECTION_BUY and trend_score < -8:
            conflict_count += 1
            conflict_penalty += 8
            warnings.append("ADX confirms trend strength against the BUY direction.")
        elif direction == DIRECTION_SELL and trend_score > 8:
            conflict_count += 1
            conflict_penalty += 8
            warnings.append("ADX confirms trend strength against the SELL direction.")

    stochastic_k = indicators.get("stochastic_k")
    stochastic_d = indicators.get("stochastic_d")
    if stochastic_k is not None and stochastic_d is not None:
        if direction == DIRECTION_BUY and stochastic_k < stochastic_d:
            conflict_count += 1
            conflict_penalty += 5
            warnings.append("Stochastic momentum diverges against the BUY setup.")
        elif direction == DIRECTION_SELL and stochastic_k > stochastic_d:
            conflict_count += 1
            conflict_penalty += 5
            warnings.append("Stochastic momentum diverges against the SELL setup.")

    rsi = indicators.get("rsi")
    late_entry_warning = False
    if rsi is not None:
        if direction == DIRECTION_BUY and rsi >= 70:
            late_entry_warning = True
            conflict_penalty += 6 if rsi < 78 else 10
            warnings.append("RSI is overbought; avoid late BUY entries after an extended move.")
        elif direction == DIRECTION_SELL and rsi <= 30:
            late_entry_warning = True
            conflict_penalty += 6 if rsi > 22 else 10
            warnings.append("RSI is oversold; avoid late SELL entries after an extended move.")

    if conflict_count >= 3:
        severe_conflict = True

    return {
        "conflict_count": conflict_count,
        "severe_conflict": severe_conflict,
        "late_entry_warning": late_entry_warning,
        "conflict_penalty": conflict_penalty,
        "warnings": warnings,
    }


def _opposed(left: int, right: int) -> bool:
    return (left > 0 and right < 0) or (left < 0 and right > 0)


def _confidence_band(confidence: int) -> str:
    if confidence >= 90:
        return "INSTITUTIONAL_GRADE"
    if confidence >= 80:
        return "HIGH_CONVICTION"
    if confidence >= 65:
        return "MODERATE"
    if confidence >= 50:
        return "LOW"
    return "AVOID"


def _qa_status(status: str, confidence: int, qa_analysis: dict[str, Any]) -> str:
    if status in {STATUS_NO_TRADE, STATUS_DATA_UNAVAILABLE} or qa_analysis["severe_conflict"] or confidence < 50:
        return "FAIL"
    if qa_analysis["conflict_count"] > 0 or confidence < 65:
        return "REVIEW"
    if qa_analysis["late_entry_warning"] and confidence < settings.signal_publish_confidence_threshold:
        return "REVIEW"
    return "PASS"


def _risk_reward_score(risk_reward: str | float | int | None) -> int:
    ratio = _risk_reward_number(risk_reward)
    if ratio >= 2:
        return 10
    if ratio >= 1.5:
        return 6
    if ratio > 0:
        return -4
    return 0


def _risk_reward_number(risk_reward: str | float | int | None) -> float:
    if risk_reward is None:
        return 0.0
    if isinstance(risk_reward, (float, int)):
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


def _quality_grade(confidence: int, status: str) -> str:
    if confidence >= 90 and status == STATUS_ACTIVE:
        return "A+"
    if confidence >= 80 and status == STATUS_ACTIVE:
        return "A"
    if confidence >= 70 and status in {STATUS_ACTIVE, STATUS_WATCHLIST}:
        return "B"
    if confidence >= 60:
        return "C"
    return "D"


def _publish_blockers(
    status: str,
    confidence: int,
    data_available: bool,
    severe_conflict: bool,
    qa_status: str,
    trade_levels: dict[str, float | str | None],
    tradability: dict[str, Any],
) -> list[str]:
    blockers = []
    threshold = settings.signal_publish_confidence_threshold
    if not data_available:
        blockers.append("Market data is unavailable for this signal.")
    if status != STATUS_ACTIVE:
        blockers.append("Only ACTIVE signals can be published.")
    if confidence < threshold:
        blockers.append(f"Confidence is below the publish threshold of {threshold}%.")
    if severe_conflict:
        blockers.append("Severe technical conflict detected; manual review required.")
    if qa_status != "PASS":
        blockers.append(f"QA status is {qa_status}; only PASS signals can be published.")
    has_trade_plan = all(
        trade_levels.get(key) is not None
        for key in ("entry", "stop_loss", "take_profit_1", "take_profit_2")
    )
    if not has_trade_plan:
        blockers.append("Trade plan is incomplete.")
    if trade_levels.get("risk_reward") is None:
        blockers.append("Risk/reward is unavailable.")
    if tradability.get("tradable") is False:
        blockers.append("Live broker price is not tradable.")
    if tradability.get("live_bid") is None or tradability.get("live_ask") is None:
        blockers.append("Live bid/ask is unavailable.")
    if tradability.get("spread_status") == "TOO_WIDE":
        blockers.append("Spread is too wide for safe publishing.")
    if tradability.get("price_reconciliation_status") == "FAIL":
        blockers.append("Signal entry is too far from live tradable price.")
    return blockers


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

