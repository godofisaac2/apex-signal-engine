from __future__ import annotations

from typing import Any

from app.core.config import settings


DIRECTION_BUY = "BUY"
DIRECTION_SELL = "SELL"
DIRECTION_NEUTRAL = "NEUTRAL"

STATUS_ACTIVE = "ACTIVE"
STATUS_WATCHLIST = "WATCHLIST"
STATUS_NO_TRADE = "NO_TRADE"
STATUS_DATA_UNAVAILABLE = "DATA_UNAVAILABLE"

SUMMARY_STRONG_BUY = "STRONG_BUY"
SUMMARY_BUY = "BUY"
SUMMARY_NEUTRAL = "NEUTRAL"
SUMMARY_SELL = "SELL"
SUMMARY_STRONG_SELL = "STRONG_SELL"

ATR_STOP_MULTIPLIER = 1.5
ATR_TAKE_PROFIT_1_MULTIPLIER = 1.5
ATR_TAKE_PROFIT_2_MULTIPLIER = 3.0


def direction_from_summary(summary: str) -> str:
    if summary in {SUMMARY_STRONG_BUY, SUMMARY_BUY}:
        return DIRECTION_BUY
    if summary in {SUMMARY_STRONG_SELL, SUMMARY_SELL}:
        return DIRECTION_SELL
    return DIRECTION_NEUTRAL


def status_from_summary(summary: str) -> str:
    if summary in {SUMMARY_STRONG_BUY, SUMMARY_STRONG_SELL}:
        return STATUS_ACTIVE
    if summary in {SUMMARY_BUY, SUMMARY_SELL}:
        return STATUS_WATCHLIST
    return STATUS_NO_TRADE


def analyze_signal_quality(
    direction: str,
    technical_summary: dict[str, Any],
    indicators: dict[str, Any] | None = None,
) -> dict[str, Any]:
    indicators = _normalized_indicators(indicators or {})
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


def calibrated_confidence(
    overall_summary: str,
    technical_summary: dict[str, Any],
    status: str,
    qa_analysis: dict[str, Any],
) -> int:
    confidence = confidence_from_summary(overall_summary, technical_summary)
    confidence -= int(qa_analysis.get("conflict_penalty", 0))
    if int(qa_analysis.get("conflict_count", 0)) >= 2:
        confidence = min(confidence, 78)
    if qa_analysis.get("severe_conflict"):
        confidence = min(confidence, 64)
    if status == STATUS_NO_TRADE:
        confidence = min(confidence, 50)
    return max(0, min(100, int(round(confidence))))


def confidence_from_summary(summary: str, technical_summary: dict[str, Any] | None = None) -> int:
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


def confidence_band(confidence: int) -> str:
    if confidence >= 90:
        return "INSTITUTIONAL_GRADE"
    if confidence >= 80:
        return "HIGH_CONVICTION"
    if confidence >= 65:
        return "MODERATE"
    if confidence >= 50:
        return "LOW"
    return "AVOID"


def qa_status(status: str, confidence: int, qa_analysis: dict[str, Any]) -> str:
    if status in {STATUS_NO_TRADE, STATUS_DATA_UNAVAILABLE} or qa_analysis["severe_conflict"] or confidence < 50:
        return "FAIL"
    if qa_analysis["conflict_count"] > 0 or confidence < 65:
        return "REVIEW"
    if qa_analysis["late_entry_warning"] and confidence < settings.signal_publish_confidence_threshold:
        return "REVIEW"
    return "PASS"


def quality_grade(confidence: int, status: str) -> str:
    if confidence >= 90 and status == STATUS_ACTIVE:
        return "A+"
    if confidence >= 80 and status == STATUS_ACTIVE:
        return "A"
    if confidence >= 70 and status in {STATUS_ACTIVE, STATUS_WATCHLIST}:
        return "B"
    if confidence >= 60:
        return "C"
    return "D"


def risk_reward_number(risk_reward: str | float | int | None) -> float:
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


def risk_reward_score(risk_reward: str | float | int | None) -> int:
    ratio = risk_reward_number(risk_reward)
    if ratio >= 2:
        return 10
    if ratio >= 1.5:
        return 6
    if ratio > 0:
        return -4
    return 0


def publish_blockers(
    status: str,
    confidence: int,
    data_available: bool,
    severe_conflict: bool,
    qa_status_value: str,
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
    if qa_status_value != "PASS":
        blockers.append(f"QA status is {qa_status_value}; only PASS signals can be published.")
    has_trade_plan = all(
        trade_levels.get(key) is not None
        for key in ("entry", "stop_loss", "take_profit_1", "take_profit_2")
    )
    if not has_trade_plan:
        blockers.append("Trade plan is incomplete.")
    if trade_levels.get("risk_reward") is None:
        blockers.append("Risk/reward is unavailable.")
    has_bid_ask = tradability.get("live_bid") is not None and tradability.get("live_ask") is not None
    if tradability.get("market_open") is False:
        blockers.append("Market is closed.")
    if tradability.get("quote_fresh") is False and has_bid_ask:
        blockers.append("Broker quote is stale.")
    if tradability.get("tradable") is False and not has_bid_ask:
        blockers.append("Broker-tradable bid/ask unavailable.")
    reconciliation_warning = str(tradability.get("price_reconciliation_warning") or "")
    if "Indicative Apex price only" in reconciliation_warning:
        blockers.append("Indicative Apex price only; broker-tradable bid/ask is unavailable for publishing.")
    if tradability.get("spread_status") == "TOO_WIDE":
        blockers.append("Spread is too wide for safe publishing.")
    if tradability.get("price_reconciliation_status") == "FAIL":
        blockers.append("Signal entry is too far from live tradable price.")
    if risk_reward_number(trade_levels.get("risk_reward")) < 1.5:
        blockers.append("Signal risk/reward is below 1:1.5.")
    return _unique_messages(blockers)


def build_signal_quality_profile(
    overall_summary: str,
    technical_summary: dict[str, Any],
    indicators: dict[str, Any] | None = None,
    status: str | None = None,
    direction: str | None = None,
    data_available: bool = True,
    trade_levels: dict[str, float | str | None] | None = None,
    tradability: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Shared QA, confidence, and publish calibration for all signal surfaces."""
    status = status or status_from_summary(overall_summary)
    direction = direction or direction_from_summary(overall_summary)
    qa_analysis = analyze_signal_quality(direction, technical_summary, indicators)
    confidence = calibrated_confidence(overall_summary, technical_summary, status, qa_analysis)
    qa_status_value = qa_status(status, confidence, qa_analysis)
    trade_levels = trade_levels or {}
    tradability = tradability or {}
    blockers = publish_blockers(
        status=status,
        confidence=confidence,
        data_available=data_available,
        severe_conflict=bool(qa_analysis["severe_conflict"]),
        qa_status_value=qa_status_value,
        trade_levels=trade_levels,
        tradability=tradability,
    )

    return {
        "confidence": confidence,
        "confidence_band": confidence_band(confidence),
        "qa_status": qa_status_value,
        "conflict_count": int(qa_analysis["conflict_count"]),
        "severe_conflict": bool(qa_analysis["severe_conflict"]),
        "late_entry_warning": bool(qa_analysis["late_entry_warning"]),
        "conflict_penalty": int(qa_analysis["conflict_penalty"]),
        "publish_blockers": blockers,
        "publish_eligible": not blockers,
        "quality_grade": quality_grade(confidence, status),
        "warnings": qa_analysis["warnings"],
    }


def calculate_trade_levels(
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


def price_precision(pair: str) -> int:
    normalized = str(pair).upper().replace("/", "").replace("_", "")
    if normalized == "XAUUSD":
        return 2
    if normalized.endswith("JPY"):
        return 3
    return 5


def _normalized_indicators(indicators: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(indicators)
    stochastic = normalized.get("stochastic")
    if isinstance(stochastic, dict):
        normalized.setdefault("stochastic_k", stochastic.get("k"))
        normalized.setdefault("stochastic_d", stochastic.get("d"))
    return normalized


def _opposed(left: int | float, right: int | float) -> bool:
    return (left > 0 and right < 0) or (left < 0 and right > 0)


def _unique_messages(messages: list[str]) -> list[str]:
    unique = []
    seen = set()
    for message in messages:
        if message not in seen:
            unique.append(message)
            seen.add(message)
    return unique
