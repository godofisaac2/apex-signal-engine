from __future__ import annotations

from typing import Any

import pandas as pd

from app.services.indicator_service import calculate_indicators
from app.services.market_data_service import MIN_CANDLES_PER_SERIES, SUPPORTED_TIMEFRAMES, get_candles
from app.services import signal_quality_service as quality
from app.services.signal_tradability_service import assess_signal_tradability
from app.services.final_decision_service import build_final_trade_decision
from app.services.timeframe_roles import TIMEFRAME_ROLES, add_timeframe_role, timeframe_role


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
    primary = _get_single_timeframe_summary(pair=pair, timeframe=timeframe)
    decision = get_multi_timeframe_decision(pair=pair, primary_timeframe=timeframe, primary_summary=primary)
    mtf_signals = {row["timeframe"]: row for row in decision.get("timeframe_breakdown", [])}
    return {
        **add_timeframe_role(primary, timeframe),
        **decision,
        "timeframe_roles": dict(TIMEFRAME_ROLES),
        "final_decision": build_final_trade_decision({**primary, **decision, **decision.get("tradability", {})}, mtf_signals=mtf_signals, primary_timeframe="1h"),
    }


def _get_single_timeframe_summary(pair: str, timeframe: str) -> dict[str, Any]:
    candles = get_candles(pair=pair, timeframe=timeframe, limit=MIN_CANDLES_PER_SERIES)
    indicators = calculate_indicators(pd.DataFrame(candles), include_dataframe=True)
    summary = classify_technical_summary(indicators)
    direction = _direction_from_summary(summary["overall_summary"])
    status = quality.status_from_summary(summary["overall_summary"])
    trade_levels = quality.calculate_trade_levels(
        direction=direction,
        price=indicators.get("latest_close"),
        atr=indicators.get("atr"),
        precision=quality.price_precision(pair),
    )
    tradability = assess_signal_tradability(pair=pair, timeframe=timeframe, entry=trade_levels["entry"])
    quality_profile = quality.build_signal_quality_profile(
        overall_summary=summary["overall_summary"],
        technical_summary=summary,
        indicators=indicators,
        status=status,
        direction=direction,
        data_available=True,
        trade_levels=trade_levels,
        tradability=tradability,
    )
    indicators.pop("dataframe", None)

    return {
        "pair": pair.upper(),
        "timeframe": timeframe,
        "timeframe_role": timeframe_role(timeframe),
        "primary_setup_timeframe": TIMEFRAME_ROLES["primary_setup"],
        "bias_timeframe": TIMEFRAME_ROLES["bias_filter"],
        "entry_confirmation_timeframe": TIMEFRAME_ROLES["entry_confirmation"],
        "data_available": True,
        "calculated_timestamp": indicators["calculated_timestamp"],
        "latest_close": indicators["latest_close"],
        "entry": trade_levels["entry"],
        "stop_loss": trade_levels["stop_loss"],
        "take_profit_1": trade_levels["take_profit_1"],
        "take_profit_2": trade_levels["take_profit_2"],
        "risk_reward": trade_levels["risk_reward"],
        "primary_signal_confidence": quality_profile["confidence"],
        "primary_signal_qa_status": quality_profile["qa_status"],
        "confidence_band": quality_profile["confidence_band"],
        "conflict_count": quality_profile["conflict_count"],
        "severe_conflict": quality_profile["severe_conflict"],
        "late_entry_warning": quality_profile["late_entry_warning"],
        "publish_blockers": quality_profile["publish_blockers"],
        "publish_eligible": quality_profile["publish_eligible"],
        "quality_grade": quality_profile["quality_grade"],
        **summary,
    }


def get_multi_timeframe_summary(pair: str) -> dict[str, Any]:
    summaries, warnings = _safe_timeframe_summaries(pair)
    rows = []
    for timeframe, summary in summaries.items():
        row = _timeframe_breakdown_row(timeframe, summary)
        row.update(
            {
                "overall_summary": summary["overall_summary"],
                "moving_average_summary": summary["moving_average_summary"],
                "indicator_summary": summary["indicator_summary"],
                "score": summary["score"],
            }
        )
        rows.append(row)
    return {
        "pair": pair.upper(),
        "rows": rows,
        "multi_timeframe_bias": _multi_timeframe_bias(rows),
        "partial": bool(warnings),
        "warnings": warnings,
    }


def get_multi_timeframe_decision(
    pair: str,
    primary_timeframe: str = "1h",
    primary_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    summaries, warnings = _safe_timeframe_summaries(pair)
    if primary_summary is not None:
        summaries[primary_timeframe] = primary_summary
        warnings = [w for w in warnings if w.get("timeframe") != primary_timeframe]
    return build_multi_timeframe_decision(pair=pair, primary_timeframe=primary_timeframe, summaries=summaries, warnings=warnings)


def build_multi_timeframe_decision(
    pair: str,
    primary_timeframe: str,
    summaries: dict[str, dict[str, Any]],
    tradability: dict[str, Any] | None = None,
    warnings: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    ordered = [timeframe for timeframe in SUPPORTED_TIMEFRAMES if timeframe in summaries]
    primary = summaries[primary_timeframe]
    breakdown = [_timeframe_breakdown_row(timeframe, summaries[timeframe]) for timeframe in ordered]
    primary_direction = _direction_from_summary(primary["overall_summary"])
    lower_rows = [row for row in breakdown if row["timeframe"] in {"5m", "15m"}]
    higher_rows = [row for row in breakdown if row["timeframe"] in {"4h", "1d"}]
    lower_bias = _bias_from_rows(lower_rows)
    higher_bias = _bias_from_rows(higher_rows)
    alignment_score = _alignment_score(breakdown, primary_direction)
    mtf_conflict = _mtf_conflict(primary_direction, lower_bias, higher_bias)
    late_entry_warning = _late_entry_from_reasons(primary)
    severe_conflict = mtf_conflict and alignment_score < 55

    if tradability is None:
        try:
            tradability = assess_signal_tradability(
                pair=pair,
                timeframe=primary_timeframe,
                entry=primary.get("latest_close"),
            )
        except Exception as exc:
            tradability = {
                "tradable": False,
                "spread_status": "UNKNOWN",
                "price_reconciliation_status": "UNKNOWN",
                "price_reconciliation_warning": f"Tradability unavailable: {exc}",
            }

    decision = _final_decision(
        primary=primary,
        primary_direction=primary_direction,
        lower_bias=lower_bias,
        higher_bias=higher_bias,
        alignment_score=alignment_score,
        mtf_conflict=mtf_conflict,
        severe_conflict=severe_conflict,
        late_entry_warning=late_entry_warning,
        tradability=tradability,
    )

    summary = _decision_summary(pair, primary_timeframe, primary, decision, alignment_score, higher_bias, lower_bias)
    key_risks = _key_risks(mtf_conflict, late_entry_warning, tradability)

    return {
        "primary_timeframe": primary_timeframe,
        "current_price": primary.get("latest_close"),
        "primary_signal_confidence": primary.get("primary_signal_confidence", primary.get("confidence")),
        "primary_signal_qa_status": primary.get("primary_signal_qa_status", _timeframe_qa_status(primary)),
        "mtf_adjusted_confidence": _mtf_adjusted_confidence(primary, alignment_score, mtf_conflict, severe_conflict, late_entry_warning),
        "mtf_decision": decision,
        "timeframe_breakdown": breakdown,
        "lower_timeframe_bias": lower_bias,
        "higher_timeframe_bias": higher_bias,
        "alignment_score": alignment_score,
        "mtf_conflict": mtf_conflict,
        "decision": decision,
        "decision_reason": summary,
        "recommended_action": _recommended_action(decision),
        "risk_notes": key_risks,
        "invalidation_level": _invalidation_level(primary_direction, primary.get("latest_close"), primary.get("score")),
        "summary": summary,
        "what_this_means": _what_this_means(decision, higher_bias, lower_bias),
        "key_risks": key_risks,
        "next_confirmation_to_watch": _next_confirmation(primary_direction, decision),
        "tradability": tradability,
        "timeframe_roles": dict(TIMEFRAME_ROLES),
        "partial": bool(warnings),
        "warnings": warnings or [],
    }


def _safe_timeframe_summaries(pair: str) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    summaries: dict[str, dict[str, Any]] = {}
    warnings: list[dict[str, Any]] = []
    for timeframe in SUPPORTED_TIMEFRAMES:
        try:
            summaries[timeframe] = _get_single_timeframe_summary(pair=pair, timeframe=timeframe)
        except Exception as exc:
            summaries[timeframe] = _unavailable_timeframe_summary(pair=pair, timeframe=timeframe, error=str(exc))
            warnings.append({
                "timeframe": timeframe,
                "status": "DATA_UNAVAILABLE",
                "message": f"{timeframe} context unavailable, showing partial multi-timeframe analysis.",
            })
    return summaries, warnings


def _unavailable_timeframe_summary(pair: str, timeframe: str, error: str) -> dict[str, Any]:
    return {
        "pair": pair.upper(),
        "timeframe": timeframe,
        "timeframe_role": timeframe_role(timeframe),
        "primary_setup_timeframe": TIMEFRAME_ROLES["primary_setup"],
        "bias_timeframe": TIMEFRAME_ROLES["bias_filter"],
        "entry_confirmation_timeframe": TIMEFRAME_ROLES["entry_confirmation"],
        "data_available": False,
        "status": "DATA_UNAVAILABLE",
        "calculated_timestamp": "",
        "latest_close": None,
        "primary_signal_confidence": 0,
        "primary_signal_qa_status": "FAIL",
        "confidence_band": "AVOID",
        "conflict_count": 0,
        "severe_conflict": False,
        "late_entry_warning": False,
        "publish_blockers": [f"{timeframe} data unavailable: {error}"],
        "publish_eligible": False,
        "quality_grade": "D",
        "moving_average_summary": SUMMARY_NEUTRAL,
        "indicator_summary": SUMMARY_NEUTRAL,
        "overall_summary": SUMMARY_NEUTRAL,
        "score": 0,
        "confidence": 0,
        "scoring_breakdown": {
            "trend_score": 0,
            "moving_average_score": 0,
            "indicator_score": 0,
            "momentum_score": 0,
            "volatility_quality_score": 0,
            "combined_score": 0,
        },
        "reasons": {
            "moving_average": [f"{timeframe} data unavailable."],
            "indicators": [f"{timeframe} data unavailable."],
            "overall": [f"{timeframe} data unavailable: {error}"],
        },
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


def _timeframe_breakdown_row(timeframe: str, summary: dict[str, Any]) -> dict[str, Any]:
    scoring = summary["scoring_breakdown"]
    fallback_profile = _timeframe_quality_profile(summary)
    confidence = int(summary.get("primary_signal_confidence", fallback_profile["confidence"]))
    qa_status = summary.get("primary_signal_qa_status", fallback_profile["qa_status"])
    return {
        "timeframe": timeframe,
        "timeframe_role": timeframe_role(timeframe),
        "data_available": bool(summary.get("data_available", True)),
        "status": summary.get("status", "OK" if summary.get("data_available", True) else "DATA_UNAVAILABLE"),
        "direction": _direction_from_summary(summary["overall_summary"]),
        "bias": _bias_from_summary(summary["overall_summary"]),
        "confidence": confidence,
        "raw_confidence": summary["confidence"],
        "confidence_band": quality.confidence_band(confidence),
        "qa_status": qa_status,
        "conflict_count": int(summary.get("conflict_count", fallback_profile["conflict_count"])),
        "severe_conflict": bool(summary.get("severe_conflict", fallback_profile["severe_conflict"])),
        "late_entry_warning": bool(summary.get("late_entry_warning", fallback_profile["late_entry_warning"])),
        "publish_blockers": summary.get("publish_blockers", fallback_profile["publish_blockers"]),
        "publish_eligible": bool(summary.get("publish_eligible", fallback_profile["publish_eligible"])),
        "quality_grade": summary.get("quality_grade", fallback_profile["quality_grade"]),
        "trend_state": _state_from_score(scoring["trend_score"], "Range"),
        "momentum_state": _state_from_score(scoring["momentum_score"], "Flat"),
        "volatility_state": _volatility_state(scoring["volatility_quality_score"]),
        "signal_strength": summary["overall_summary"],
    }


def _direction_from_summary(summary: str) -> str:
    if summary in {SUMMARY_STRONG_BUY, SUMMARY_BUY}:
        return "BUY"
    if summary in {SUMMARY_STRONG_SELL, SUMMARY_SELL}:
        return "SELL"
    return "NEUTRAL"


def _bias_from_summary(summary: str) -> str:
    direction = _direction_from_summary(summary)
    if direction == "BUY":
        return "Bullish"
    if direction == "SELL":
        return "Bearish"
    return "Neutral"


def _timeframe_qa_status(summary: dict[str, Any]) -> str:
    return _timeframe_quality_profile(summary)["qa_status"]


def _timeframe_quality_profile(summary: dict[str, Any]) -> dict[str, Any]:
    return quality.build_signal_quality_profile(
        overall_summary=summary.get("overall_summary", SUMMARY_NEUTRAL),
        technical_summary=summary,
        indicators={},
        status=quality.status_from_summary(summary.get("overall_summary", SUMMARY_NEUTRAL)),
        direction=_direction_from_summary(summary.get("overall_summary", SUMMARY_NEUTRAL)),
        data_available=True,
        trade_levels={},
        tradability={},
    )


def _state_from_score(score: int, neutral_label: str) -> str:
    if score >= 8:
        return "Bullish"
    if score <= -8:
        return "Bearish"
    return neutral_label


def _volatility_state(score: int) -> str:
    if score >= 5:
        return "Tradeable"
    if score <= -5:
        return "Unsuitable"
    return "Neutral"


def _bias_from_rows(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "Neutral"
    counts = {"Bullish": 0, "Bearish": 0, "Neutral": 0}
    for row in rows:
        counts[row["bias"]] = counts.get(row["bias"], 0) + 1
    top_count = max(counts.values())
    winners = [label for label, count in counts.items() if count == top_count]
    return winners[0] if len(winners) == 1 else "Mixed"


def _alignment_score(rows: list[dict[str, Any]], primary_direction: str) -> int:
    if primary_direction == "NEUTRAL" or not rows:
        return 0
    aligned = sum(1 for row in rows if row["direction"] == primary_direction)
    return round((aligned / len(rows)) * 100)


def _mtf_conflict(primary_direction: str, lower_bias: str, higher_bias: str) -> bool:
    if primary_direction == "NEUTRAL":
        return False
    opposite = "Bearish" if primary_direction == "BUY" else "Bullish"
    return higher_bias == opposite or (higher_bias == "Mixed" and lower_bias == opposite)


def _mtf_adjusted_confidence(
    primary: dict[str, Any],
    alignment_score: int,
    mtf_conflict: bool,
    severe_conflict: bool,
    late_entry_warning: bool,
) -> int:
    confidence = int(primary.get("primary_signal_confidence", primary.get("confidence", 0)))
    if alignment_score >= 80 and not mtf_conflict:
        confidence += 4
    elif alignment_score < 40:
        confidence -= 8
    if mtf_conflict:
        confidence -= 8
    if severe_conflict:
        confidence = min(confidence, 60)
    if late_entry_warning:
        confidence -= 4
    return max(0, min(100, int(round(confidence))))


def _late_entry_from_reasons(summary: dict[str, Any]) -> bool:
    reasons = summary.get("reasons", {})
    text = " ".join(item for group in reasons.values() for item in group).lower()
    return "overbought" in text or "oversold" in text or "elevated" in text


def _final_decision(
    primary: dict[str, Any],
    primary_direction: str,
    lower_bias: str,
    higher_bias: str,
    alignment_score: int,
    mtf_conflict: bool,
    severe_conflict: bool,
    late_entry_warning: bool,
    tradability: dict[str, Any],
) -> str:
    if primary_direction == "NEUTRAL":
        return "WAIT"
    if severe_conflict or tradability.get("spread_status") == "TOO_WIDE" or tradability.get("price_reconciliation_status") == "FAIL":
        return "AVOID"
    if mtf_conflict or late_entry_warning or tradability.get("tradable") is False:
        return "REVIEW"
    primary_confidence = int(primary.get("primary_signal_confidence", primary.get("confidence", 0)))
    primary_qa_status = primary.get("primary_signal_qa_status", _timeframe_qa_status(primary))
    if primary_confidence >= 70 and primary_qa_status == "PASS" and alignment_score >= 60 and higher_bias in {_bias_from_summary(primary["overall_summary"]), "Mixed"}:
        return "TRADE"
    if lower_bias == "Mixed" or higher_bias == "Mixed":
        return "REVIEW"
    return "WAIT"


def _decision_summary(
    pair: str,
    timeframe: str,
    primary: dict[str, Any],
    decision: str,
    alignment_score: int,
    higher_bias: str,
    lower_bias: str,
) -> str:
    return (
        f"{pair.upper()} {timeframe} is {primary['overall_summary']} with {primary['confidence']}% confidence. "
        f"Multi-timeframe alignment is {alignment_score}% with higher timeframe bias {higher_bias} "
        f"and lower timeframe bias {lower_bias}; decision: {decision}."
    )


def _recommended_action(decision: str) -> str:
    return {
        "TRADE": "Consider the setup only if execution price and spread remain acceptable.",
        "WAIT": "Wait for stronger directional confirmation before acting.",
        "REVIEW": "Review conflicting timeframes or execution conditions before acting.",
        "AVOID": "Avoid publishing or trading this setup until conditions improve.",
    }[decision]


def _key_risks(mtf_conflict: bool, late_entry_warning: bool, tradability: dict[str, Any]) -> list[str]:
    risks = []
    if mtf_conflict:
        risks.append("Higher and lower timeframe structure conflicts with the selected timeframe.")
    if late_entry_warning:
        risks.append("Momentum may be extended, creating late-entry risk.")
    if tradability.get("tradable") is False:
        risks.append("Live tradable price is unavailable or not broker-backed.")
    if tradability.get("spread_status") in {"ELEVATED", "TOO_WIDE"}:
        risks.append(f"Spread status is {tradability.get('spread_status')}.")
    if not risks:
        risks.append("No major multi-timeframe risk detected, but execution risk remains.")
    return risks


def _what_this_means(decision: str, higher_bias: str, lower_bias: str) -> str:
    return f"The engine sees {higher_bias.lower()} higher-timeframe context and {lower_bias.lower()} lower-timeframe confirmation, producing a {decision} decision."


def _next_confirmation(primary_direction: str, decision: str) -> str:
    if decision == "TRADE":
        return "Confirm spread remains normal and the next candle does not invalidate momentum."
    if primary_direction == "BUY":
        return "Watch for lower-timeframe bullish continuation and a close above nearby resistance."
    if primary_direction == "SELL":
        return "Watch for lower-timeframe bearish continuation and a close below nearby support."
    return "Wait for the selected timeframe to leave neutral structure."


def _invalidation_level(direction: str, price: float | None, score: int | None) -> float | None:
    if price is None or direction == "NEUTRAL":
        return None
    buffer = abs(score or 20) / 10000
    if direction == "BUY":
        return round(price * (1 - buffer), 5)
    return round(price * (1 + buffer), 5)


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
