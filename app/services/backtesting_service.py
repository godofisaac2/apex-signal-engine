from __future__ import annotations

from typing import Any, Optional

import pandas as pd

from app.services.indicator_service import calculate_indicators
from app.services.market_data_service import MIN_CANDLES_PER_SERIES, SUPPORTED_PAIRS, SUPPORTED_TIMEFRAMES, get_candles
from app.services.outcome_service import OUTCOME_EXPIRED, OUTCOME_NO_TRADE, OUTCOME_STOP_LOSS_HIT, OUTCOME_TP1_HIT, OUTCOME_TP2_HIT
from app.services.signal_service import (
    DIRECTION_BUY,
    DIRECTION_NEUTRAL,
    DIRECTION_SELL,
    STATUS_ACTIVE,
    STATUS_NO_TRADE,
    STATUS_WATCHLIST,
    build_signal,
)
from app.services.technical_summary_service import classify_technical_summary


BACKTEST_DISCLAIMER = (
    "Backtest results are simulated using available historical/mock data and do not guarantee future performance."
)
LOOKAHEAD_CANDLES = 20
MIN_SIGNAL_HISTORY = 60
SIGNAL_STEP = 5


class BacktestValidationError(ValueError):
    pass


def run_backtest(
    pair: Optional[str] = None,
    timeframe: str = "1h",
    periods: int = 250,
    min_confidence: Optional[int] = None,
    direction: Optional[str] = None,
    include_no_trade: bool = False,
) -> dict[str, Any]:
    normalized_timeframe = timeframe
    normalized_pairs = _resolve_pairs(pair)
    _validate_timeframe(normalized_timeframe)
    _validate_periods(periods)
    normalized_direction = _validate_direction(direction)
    normalized_min_confidence = _validate_min_confidence(min_confidence)

    all_results: list[dict[str, Any]] = []
    for backtest_pair in normalized_pairs:
        all_results.extend(
            _simulate_pair(
                pair=backtest_pair,
                timeframe=normalized_timeframe,
                periods=periods,
                min_confidence=normalized_min_confidence,
                direction=normalized_direction,
                include_no_trade=include_no_trade,
            )
        )

    return _build_response(
        pair=normalized_pairs[0] if pair else "ALL",
        timeframe=normalized_timeframe,
        periods=periods,
        results=all_results,
    )


def run_default_summary() -> dict[str, Any]:
    return run_backtest(timeframe="1h", periods=250)


def _simulate_pair(
    pair: str,
    timeframe: str,
    periods: int,
    min_confidence: Optional[int],
    direction: Optional[str],
    include_no_trade: bool,
) -> list[dict[str, Any]]:
    candle_limit = min(periods, MIN_CANDLES_PER_SERIES)
    candles = get_candles(pair=pair, timeframe=timeframe, limit=candle_limit)
    if len(candles) <= MIN_SIGNAL_HISTORY + LOOKAHEAD_CANDLES:
        return []

    results = []
    final_signal_index = len(candles) - LOOKAHEAD_CANDLES - 1
    for index in range(MIN_SIGNAL_HISTORY, final_signal_index + 1, SIGNAL_STEP):
        history = candles[: index + 1]
        future = candles[index + 1 : index + 1 + LOOKAHEAD_CANDLES]
        signal = _build_historical_signal(pair=pair, timeframe=timeframe, history=history)

        if min_confidence is not None and signal["confidence"] < min_confidence:
            continue
        if direction is not None and signal["direction"] != direction:
            continue
        if signal["status"] == STATUS_NO_TRADE and not include_no_trade:
            continue

        outcome_status = _evaluate_future_outcome(signal, future)
        results.append(
            {
                "signal": {**signal, "outcome_status": outcome_status},
                "outcome_status": outcome_status,
                "r_multiple": _r_multiple(outcome_status),
            }
        )

    return results


def _build_historical_signal(pair: str, timeframe: str, history: list[dict[str, Any]]) -> dict[str, Any]:
    indicators = calculate_indicators(pd.DataFrame(history), include_dataframe=True)
    technical_summary = classify_technical_summary(indicators)
    indicators.pop("dataframe", None)
    return build_signal(
        pair=pair,
        timeframe=timeframe,
        indicators=indicators,
        technical_summary=technical_summary,
    )


def _evaluate_future_outcome(signal: dict[str, Any], future_candles: list[dict[str, Any]]) -> str:
    if signal["direction"] == DIRECTION_NEUTRAL or signal["status"] == STATUS_NO_TRADE:
        return OUTCOME_NO_TRADE

    stop_loss = signal.get("stop_loss")
    take_profit_1 = signal.get("take_profit_1")
    take_profit_2 = signal.get("take_profit_2")
    if stop_loss is None or take_profit_1 is None or take_profit_2 is None:
        return OUTCOME_EXPIRED

    for candle in future_candles:
        high = float(candle["high"])
        low = float(candle["low"])

        if signal["direction"] == DIRECTION_BUY:
            if high >= take_profit_2:
                return OUTCOME_TP2_HIT
            if high >= take_profit_1:
                return OUTCOME_TP1_HIT
            if low <= stop_loss:
                return OUTCOME_STOP_LOSS_HIT
        elif signal["direction"] == DIRECTION_SELL:
            if low <= take_profit_2:
                return OUTCOME_TP2_HIT
            if low <= take_profit_1:
                return OUTCOME_TP1_HIT
            if high >= stop_loss:
                return OUTCOME_STOP_LOSS_HIT

    return OUTCOME_EXPIRED


def _build_response(pair: str, timeframe: str, periods: int, results: list[dict[str, Any]]) -> dict[str, Any]:
    summary = _summarize_results(results)
    by_pair = {
        bucket_pair: _summarize_results([item for item in results if item["signal"]["pair"] == bucket_pair])
        for bucket_pair in sorted({item["signal"]["pair"] for item in results})
    }
    by_timeframe = {
        timeframe: _summarize_results([item for item in results if item["signal"]["timeframe"] == timeframe])
    }

    return {
        "pair": pair,
        "timeframe": timeframe,
        "periods": periods,
        **summary,
        "max_drawdown": _max_drawdown(results),
        "by_pair": by_pair,
        "by_timeframe": by_timeframe,
        "sample_trades": [_sample_trade(item["signal"]) for item in results[:20]],
        "disclaimer": BACKTEST_DISCLAIMER,
    }


def _summarize_results(results: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(results)
    active = sum(1 for item in results if item["signal"]["status"] == STATUS_ACTIVE)
    watchlist = sum(1 for item in results if item["signal"]["status"] == STATUS_WATCHLIST)
    no_trade = sum(1 for item in results if item["signal"]["status"] == STATUS_NO_TRADE)
    wins = sum(1 for item in results if item["outcome_status"] in {OUTCOME_TP1_HIT, OUTCOME_TP2_HIT})
    losses = sum(1 for item in results if item["outcome_status"] == OUTCOME_STOP_LOSS_HIT)
    expired = sum(1 for item in results if item["outcome_status"] == OUTCOME_EXPIRED)
    confidence_values = [item["signal"]["confidence"] for item in results]
    gross_profit = sum(max(item["r_multiple"], 0.0) for item in results)
    gross_loss = abs(sum(min(item["r_multiple"], 0.0) for item in results))

    return {
        "total_signals": total,
        "active_signals": active,
        "watchlist_signals": watchlist,
        "no_trade_count": no_trade,
        "wins": wins,
        "losses": losses,
        "expired": expired,
        "win_rate": round((wins / (wins + losses)) * 100, 2) if wins + losses else 0.0,
        "average_confidence": round(sum(confidence_values) / len(confidence_values), 2) if confidence_values else 0.0,
        "profit_factor": round(gross_profit / gross_loss, 2) if gross_loss else round(gross_profit, 2),
    }


def _sample_trade(signal: dict[str, Any]) -> dict[str, Any]:
    return {
        "signal_id": signal["signal_id"],
        "pair": signal["pair"],
        "direction": signal["direction"],
        "confidence": signal["confidence"],
        "entry": signal["entry"],
        "stop_loss": signal["stop_loss"],
        "take_profit_1": signal["take_profit_1"],
        "take_profit_2": signal["take_profit_2"],
        "outcome_status": signal["outcome_status"],
    }


def _r_multiple(outcome_status: str) -> float:
    if outcome_status == OUTCOME_TP2_HIT:
        return 2.0
    if outcome_status == OUTCOME_TP1_HIT:
        return 1.0
    if outcome_status == OUTCOME_STOP_LOSS_HIT:
        return -1.0
    return 0.0


def _max_drawdown(results: list[dict[str, Any]]) -> float:
    equity = 0.0
    peak = 0.0
    max_drawdown = 0.0
    for item in results:
        equity += item["r_multiple"]
        peak = max(peak, equity)
        max_drawdown = min(max_drawdown, equity - peak)
    return round(abs(max_drawdown), 2)


def _resolve_pairs(pair: Optional[str]) -> list[str]:
    if pair is None or str(pair).strip().upper() in {"", "ALL"}:
        return list(SUPPORTED_PAIRS)
    normalized_pair = str(pair).replace("/", "").replace("_", "").upper()
    if normalized_pair not in SUPPORTED_PAIRS:
        supported = ", ".join(SUPPORTED_PAIRS)
        raise BacktestValidationError(f"Unsupported backtest pair '{pair}'. Supported pairs: {supported}.")
    return [normalized_pair]


def _validate_timeframe(timeframe: str) -> None:
    if timeframe not in SUPPORTED_TIMEFRAMES:
        supported = ", ".join(SUPPORTED_TIMEFRAMES)
        raise BacktestValidationError(f"Unsupported backtest timeframe '{timeframe}'. Supported timeframes: {supported}.")


def _validate_periods(periods: int) -> None:
    if periods < 80 or periods > MIN_CANDLES_PER_SERIES:
        raise BacktestValidationError(f"Backtest periods must be between 80 and {MIN_CANDLES_PER_SERIES}.")


def _validate_min_confidence(min_confidence: Optional[int]) -> Optional[int]:
    if min_confidence is None:
        return None
    if min_confidence < 0 or min_confidence > 100:
        raise BacktestValidationError("min_confidence must be between 0 and 100.")
    return min_confidence


def _validate_direction(direction: Optional[str]) -> Optional[str]:
    if direction is None or direction == "":
        return None
    normalized_direction = direction.upper()
    if normalized_direction not in {DIRECTION_BUY, DIRECTION_SELL}:
        raise BacktestValidationError("Backtest direction must be BUY or SELL.")
    return normalized_direction
