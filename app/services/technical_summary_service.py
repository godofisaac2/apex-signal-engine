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
    indicators = calculate_indicators(pd.DataFrame(candles), include_dataframe=True)
    summary = classify_technical_summary(indicators)
    indicators.pop("dataframe", None)

    return {
        "pair": pair.upper(),
        "timeframe": timeframe,
        "calculated_timestamp": indicators["calculated_timestamp"],
        "latest_close": indicators["latest_close"],
        **summary,
    }


def get_multi_timeframe_summary(pair: str) -> dict[str, Any]:
    summaries = {timeframe: get_technical_summary(pair=pair, timeframe=timeframe) for timeframe in SUPPORTED_TIMEFRAMES}
    rows = [
        {
            "timeframe": timeframe,
            "overall_summary": summary["overall_summary"],
            "moving_average_summary": summary["moving_average_summary"],
            "indicator_summary": summary["indicator_summary"],
            "score": summary["score"],
        }
        for timeframe, summary in summaries.items()
    ]
    return {
        "pair": pair.upper(),
        "rows": rows,
        "multi_timeframe_bias": _multi_timeframe_bias(rows),
    }


def classify_technical_summary(indicators: dict[str, Any]) -> dict[str, Any]:
    trend_score, trend_reasons = _score_trend(indicators)
    moving_average_score, moving_average_reasons = _score_moving_averages(indicators)
    indicator_score, indicator_reasons = _score_indicators(indicators)
    if moving_average_score <= -18 < indicator_score:
        indicator_reasons.append("Indicator bounce conflicts with bearish moving-average structure, reducing bullish conviction.")
        indicator_score = int(indicator_score * 0.25)
    elif moving_average_score >= 18 > indicator_score:
        indicator_reasons.append("Indicator pullback conflicts with bullish moving-average structure, reducing bearish conviction.")
        indicator_score = int(indicator_score * 0.25)
    momentum_score, momentum_reasons = _score_recent_momentum(indicators)
    volatility_score, volatility_reasons = _score_volatility_quality(indicators)
    overall_score = trend_score + moving_average_score + indicator_score + momentum_score + volatility_score
    overall_summary = _summary_from_score(overall_score)
    scoring_breakdown = {
        "trend_score": trend_score,
        "moving_average_score": moving_average_score,
        "indicator_score": indicator_score,
        "momentum_score": momentum_score,
        "volatility_quality_score": volatility_score,
        "combined_score": overall_score,
    }

    return {
        "moving_average_summary": _summary_from_score(moving_average_score),
        "indicator_summary": _summary_from_score(indicator_score),
        "overall_summary": overall_summary,
        "score": overall_score,
        "confidence": _confidence_from_score(overall_score, overall_summary, scoring_breakdown, indicators.get("rsi")),
        "scoring_breakdown": scoring_breakdown,
        "reasons": {
            "moving_average": trend_reasons + moving_average_reasons,
            "indicators": indicator_reasons + momentum_reasons + volatility_reasons,
            "overall": [
                f"Trend score: {trend_score}.",
                f"Moving average score: {moving_average_score}.",
                f"Indicator score: {indicator_score}.",
                f"Momentum score: {momentum_score}.",
                f"Volatility quality score: {volatility_score}.",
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
        score += 10
        reasons.append("Latest close is above SMA.")
    elif latest_close < sma:
        score -= 10
        reasons.append("Latest close is below SMA.")
    else:
        reasons.append("Latest close is equal to SMA.")

    if latest_close > ema:
        score += 12
        reasons.append("Latest close is above EMA.")
    elif latest_close < ema:
        score -= 12
        reasons.append("Latest close is below EMA.")
    else:
        reasons.append("Latest close is equal to EMA.")

    if ema is not None and sma is not None:
        if latest_close > ema > sma:
            score += 8
            reasons.append("EMA is aligned above SMA with price above both averages.")
        elif latest_close < ema < sma:
            score -= 8
            reasons.append("EMA is aligned below SMA with price below both averages.")
        else:
            reasons.append("EMA/SMA alignment is mixed.")

    return score, reasons


def _score_trend(indicators: dict[str, Any]) -> tuple[int, list[str]]:
    df = indicators.get("dataframe")
    if df is None or len(df) < 50:
        return 0, ["Not enough candle history to score trend."]

    closes = df["close"].tail(50)
    first_close = float(closes.iloc[0])
    latest_close = float(closes.iloc[-1])
    if first_close == 0:
        return 0, ["Trend slope is unavailable."]

    slope_pct = ((latest_close - first_close) / first_close) * 100
    adx = indicators.get("adx") or 0
    trend_strength_bonus = 6 if adx >= 25 else 0

    if slope_pct > 0.35:
        return 12 + trend_strength_bonus, f"Fifty-candle trend is bullish ({slope_pct:.2f}%).".splitlines()
    if slope_pct > 0.12:
        return 7 + trend_strength_bonus, f"Fifty-candle trend leans bullish ({slope_pct:.2f}%).".splitlines()
    if slope_pct < -0.35:
        return -12 - trend_strength_bonus, f"Fifty-candle trend is bearish ({slope_pct:.2f}%).".splitlines()
    if slope_pct < -0.12:
        return -7 - trend_strength_bonus, f"Fifty-candle trend leans bearish ({slope_pct:.2f}%).".splitlines()
    return 0, [f"Fifty-candle trend is range-bound ({slope_pct:.2f}%)."]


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
        return 10, "RSI is overbought but confirms strong bullish momentum."
    if rsi <= 30:
        return -10, "RSI is oversold and confirms strong bearish momentum."
    if rsi > 58:
        return 14, "RSI shows bullish momentum."
    if rsi < 42:
        return -14, "RSI shows bearish momentum."
    if rsi > 52:
        return 6, "RSI leans bullish."
    if rsi < 48:
        return -6, "RSI leans bearish."
    return 0, "RSI is neutral."


def _score_macd(macd_value: float | None, signal: float | None, histogram: float | None) -> tuple[int, str]:
    if macd_value is None or signal is None or histogram is None:
        return 0, "MACD is unavailable."
    if macd_value > signal and histogram > 0:
        return 18, "MACD is above signal with positive histogram."
    if macd_value < signal and histogram < 0:
        return -18, "MACD is below signal with negative histogram."
    return 0, "MACD is mixed."


def _score_stochastic(stochastic_k: float | None, stochastic_d: float | None) -> tuple[int, str]:
    if stochastic_k is None or stochastic_d is None:
        return 0, "Stochastic is unavailable."
    if stochastic_k <= 20 and stochastic_k > stochastic_d:
        return 8, "Stochastic is oversold and turning upward."
    if stochastic_k >= 80 and stochastic_k < stochastic_d:
        return -8, "Stochastic is overbought and turning downward."
    if stochastic_k > stochastic_d and stochastic_k < 80:
        return 6, "Stochastic K is above D."
    if stochastic_k < stochastic_d and stochastic_k > 20:
        return -6, "Stochastic K is below D."
    return 0, "Stochastic is neutral."


def _score_adx(adx: float | None, current_indicator_score: int) -> tuple[int, str]:
    if adx is None:
        return 0, "ADX is unavailable."
    if adx >= 25 and current_indicator_score > 0:
        return 8, "ADX confirms bullish trend strength."
    if adx >= 25 and current_indicator_score < 0:
        return -8, "ADX confirms bearish trend strength."
    if adx < 20:
        return 0, "ADX shows weak trend strength."
    return 0, "ADX is moderate."


def _summary_from_score(score: int) -> str:
    if score >= 45:
        return SUMMARY_STRONG_BUY
    if score >= 18:
        return SUMMARY_BUY
    if score > -18:
        return SUMMARY_NEUTRAL
    if score <= -45:
        return SUMMARY_STRONG_SELL
    return SUMMARY_SELL


def _score_recent_momentum(indicators: dict[str, Any]) -> tuple[int, list[str]]:
    df = indicators.get("dataframe")
    if df is None or len(df) < 12:
        return 0, ["Not enough candle history to score recent momentum."]

    closes = df["close"].tail(12)
    latest_close = float(closes.iloc[-1])
    previous_close = float(closes.iloc[0])
    if previous_close == 0:
        return 0, ["Recent momentum is unavailable."]

    slope_pct = ((latest_close - previous_close) / previous_close) * 100
    if slope_pct > 0.20:
        return 14, [f"Recent 12-candle slope is bullish ({slope_pct:.2f}%)."]
    if slope_pct > 0.05:
        return 7, [f"Recent 12-candle slope leans bullish ({slope_pct:.2f}%)."]
    if slope_pct < -0.20:
        return -14, [f"Recent 12-candle slope is bearish ({slope_pct:.2f}%)."]
    if slope_pct < -0.05:
        return -7, [f"Recent 12-candle slope leans bearish ({slope_pct:.2f}%)."]
    return 0, [f"Recent 12-candle slope is flat ({slope_pct:.2f}%)."]


def _score_volatility_quality(indicators: dict[str, Any]) -> tuple[int, list[str]]:
    latest_close = indicators.get("latest_close")
    atr = indicators.get("atr")
    base_score = _directional_score_without_volatility(indicators)

    if latest_close is None or atr is None or latest_close <= 0:
        return 0, ["ATR volatility quality is unavailable."]

    atr_pct = (atr / latest_close) * 100
    if 0.04 <= atr_pct <= 0.45:
        score = 6 if base_score > 0 else -6 if base_score < 0 else 0
        return score, [f"ATR volatility is tradeable at {atr_pct:.2f}% of price."]
    if atr_pct > 0.90:
        score = -5 if base_score > 0 else 5 if base_score < 0 else 0
        return score, [f"ATR volatility is elevated at {atr_pct:.2f}% of price."]
    if atr_pct < 0.02:
        score = -base_score
        return score, [f"ATR volatility is too subdued at {atr_pct:.2f}% of price, reducing directional conviction."]
    return 0, [f"ATR volatility is subdued at {atr_pct:.2f}% of price."]


def _directional_score_without_volatility(indicators: dict[str, Any]) -> int:
    ma_score, _ = _score_moving_averages(indicators)
    indicator_score, _ = _score_indicators(indicators)
    momentum_score, _ = _score_recent_momentum(indicators)
    return ma_score + indicator_score + momentum_score


def _confidence_from_score(score: int, summary: str, scoring_breakdown: dict[str, int], rsi: float | None) -> int:
    if summary == SUMMARY_NEUTRAL:
        return max(45, min(55, 50 + round(abs(score) / 4)))

    direction = 1 if score > 0 else -1
    component_scores = [
        scoring_breakdown["trend_score"],
        scoring_breakdown["moving_average_score"],
        scoring_breakdown["indicator_score"],
        scoring_breakdown["momentum_score"],
        scoring_breakdown["volatility_quality_score"],
    ]
    strong_agreements = sum(1 for value in component_scores if value * direction >= 6)
    confidence = max(50, min(95, 50 + round(abs(score) * 0.55)))

    if strong_agreements < 4:
        confidence = min(confidence, 90)

    if rsi is not None and (rsi >= 78 or rsi <= 22):
        confidence -= 5

    return max(45, min(95, confidence))


def _multi_timeframe_bias(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "Neutral"
    counts = {"Bullish": 0, "Bearish": 0, "Neutral": 0}
    for row in rows:
        summary = row["overall_summary"]
        if summary in {SUMMARY_STRONG_BUY, SUMMARY_BUY}:
            counts["Bullish"] += 1
        elif summary in {SUMMARY_STRONG_SELL, SUMMARY_SELL}:
            counts["Bearish"] += 1
        else:
            counts["Neutral"] += 1
    majority = (len(rows) // 2) + 1
    for label, count in counts.items():
        if count >= majority:
            return label
    return "Mixed"
