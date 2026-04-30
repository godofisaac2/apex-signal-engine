from __future__ import annotations

from typing import Any

import pandas as pd

from app.services.indicator_service import calculate_indicators
from app.services.market_data_service import MIN_CANDLES_PER_SERIES, SUPPORTED_TIMEFRAMES, get_candles


SUMMARY_STRONG_BUY = "STRONG_BUY"
SUMMARY_BUY = "BUY"
SUMMARY_NEUTRAL = "NEUTRAL"
SUMMARY_SELL = "SELL"
SUMMARY_STRONG_SELL = "STRONG_SELL"

SUMMARY_VALUES = (
    SUMMARY_STRONG_BUY,
    SUMMARY_BUY,
    SUMMARY_NEUTRAL,
    SUMMARY_SELL,
    SUMMARY_STRONG_SELL,
)


def get_technical_summary(pair: str, timeframe: str) -> dict[str, Any]:
    candles = get_candles(pair=pair, timeframe=timeframe, limit=MIN_CANDLES_PER_SERIES)
    indicators = calculate_indicators(pd.DataFrame(candles))
    summary = classify_technical_summary(indicators)

    return {
        "pair": pair.upper(),
        "timeframe": timeframe,
        "calculated_timestamp": indicators["calculated_timestamp"],
        "latest_close": indicators["latest_close"],
        **summary,
    }


def get_multi_timeframe_summary(pair: str) -> dict[str, Any]:
    return {
        "pair": pair.upper(),
        "timeframes": {
            timeframe: get_technical_summary(pair=pair, timeframe=timeframe)
            for timeframe in SUPPORTED_TIMEFRAMES
        },
    }


def classify_technical_summary(indicators: dict[str, Any]) -> dict[str, Any]:
    moving_average_score, moving_average_reasons = _score_moving_averages(indicators)
    indicator_score, indicator_reasons = _score_indicators(indicators)
    overall_score = moving_average_score + indicator_score

    return {
        "moving_average_summary": _summary_from_score(moving_average_score),
        "indicator_summary": _summary_from_score(indicator_score),
        "overall_summary": _summary_from_score(overall_score),
        "reasons": {
            "moving_average": moving_average_reasons,
            "indicators": indicator_reasons,
            "overall": [
                f"Moving average score: {moving_average_score}.",
                f"Indicator score: {indicator_score}.",
                f"Combined score: {overall_score}.",
            ],
        },
    }


def _score_moving_averages(indicators: dict[str, Any]) -> tuple[int, list[str]]:
    latest_close = indicators["latest_close"]
    sma = indicators["sma"]
    ema = indicators["ema"]
    score = 0
    reasons = []

    if latest_close is None or sma is None or ema is None:
        return 0, ["Not enough candle history to score moving averages."]

    if latest_close > sma:
        score += 1
        reasons.append("Latest close is above SMA.")
    elif latest_close < sma:
        score -= 1
        reasons.append("Latest close is below SMA.")
    else:
        reasons.append("Latest close is equal to SMA.")

    if latest_close > ema:
        score += 1
        reasons.append("Latest close is above EMA.")
    elif latest_close < ema:
        score -= 1
        reasons.append("Latest close is below EMA.")
    else:
        reasons.append("Latest close is equal to EMA.")

    return score, reasons


def _score_indicators(indicators: dict[str, Any]) -> tuple[int, list[str]]:
    score = 0
    reasons = []

    rsi_score, rsi_reason = _score_rsi(indicators.get("rsi"))
    score += rsi_score
    reasons.append(rsi_reason)

    macd = indicators.get("macd", {})
    macd_score, macd_reason = _score_macd(macd.get("value"), macd.get("signal"), macd.get("histogram"))
    score += macd_score
    reasons.append(macd_reason)

    stochastic = indicators.get("stochastic", {})
    stochastic_score, stochastic_reason = _score_stochastic(stochastic.get("k"), stochastic.get("d"))
    score += stochastic_score
    reasons.append(stochastic_reason)

    adx_score, adx_reason = _score_adx(indicators.get("adx"), score)
    score += adx_score
    reasons.append(adx_reason)

    return score, reasons


def _score_rsi(rsi: float | None) -> tuple[int, str]:
    if rsi is None:
        return 0, "RSI is unavailable."
    if rsi >= 70:
        return -1, "RSI is overbought."
    if rsi <= 30:
        return 1, "RSI is oversold."
    if rsi > 55:
        return 1, "RSI shows bullish momentum."
    if rsi < 45:
        return -1, "RSI shows bearish momentum."
    return 0, "RSI is neutral."


def _score_macd(macd_value: float | None, signal: float | None, histogram: float | None) -> tuple[int, str]:
    if macd_value is None or signal is None or histogram is None:
        return 0, "MACD is unavailable."
    if macd_value > signal and histogram > 0:
        return 1, "MACD is above signal with positive histogram."
    if macd_value < signal and histogram < 0:
        return -1, "MACD is below signal with negative histogram."
    return 0, "MACD is mixed."


def _score_stochastic(stochastic_k: float | None, stochastic_d: float | None) -> tuple[int, str]:
    if stochastic_k is None or stochastic_d is None:
        return 0, "Stochastic is unavailable."
    if stochastic_k <= 20 and stochastic_k > stochastic_d:
        return 1, "Stochastic is oversold and turning upward."
    if stochastic_k >= 80 and stochastic_k < stochastic_d:
        return -1, "Stochastic is overbought and turning downward."
    if stochastic_k > stochastic_d and stochastic_k < 80:
        return 1, "Stochastic K is above D."
    if stochastic_k < stochastic_d and stochastic_k > 20:
        return -1, "Stochastic K is below D."
    return 0, "Stochastic is neutral."


def _score_adx(adx: float | None, current_indicator_score: int) -> tuple[int, str]:
    if adx is None:
        return 0, "ADX is unavailable."
    if adx >= 25 and current_indicator_score > 0:
        return 1, "ADX confirms bullish trend strength."
    if adx >= 25 and current_indicator_score < 0:
        return -1, "ADX confirms bearish trend strength."
    if adx < 20:
        return 0, "ADX shows weak trend strength."
    return 0, "ADX is moderate."


def _summary_from_score(score: int) -> str:
    if score >= 3:
        return SUMMARY_STRONG_BUY
    if score >= 1:
        return SUMMARY_BUY
    if score == 0:
        return SUMMARY_NEUTRAL
    if score <= -3:
        return SUMMARY_STRONG_SELL
    return SUMMARY_SELL
