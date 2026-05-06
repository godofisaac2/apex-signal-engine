from __future__ import annotations

from typing import Any, Optional

from app.schemas.copilot import COPILOT_DISCLAIMER
from app.services.market_data_service import SUPPORTED_PAIRS
from app.services.cache_service import ENDPOINT_TTLS, signal_engine_cache, with_cache_metadata
from app.services.scanner_service import scan_market
from app.services.signal_history_service import get_history_performance
from app.services.signal_service import DIRECTION_BUY, DIRECTION_SELL, STATUS_ACTIVE, STATUS_WATCHLIST, get_signal, get_signals
from app.services.technical_summary_service import get_multi_timeframe_summary, get_technical_summary
from app.services.technical_matrix_service import get_technical_matrix


SUPPORTED_CONTEXT_TYPES = {"general", "signal", "scanner", "technical", "telegram", "performance"}


class CopilotValidationError(ValueError):
    pass


def answer_question(
    question: str,
    pair: Optional[str] = None,
    timeframe: str = "1h",
    context_type: Optional[str] = "general",
) -> dict[str, Any]:
    if not question or not question.strip():
        raise CopilotValidationError("question is required.")
    normalized_context = (context_type or "general").lower()
    if normalized_context not in SUPPORTED_CONTEXT_TYPES:
        valid = ", ".join(sorted(SUPPORTED_CONTEXT_TYPES))
        raise CopilotValidationError(f"Unsupported context_type '{context_type}'. Supported values: {valid}.")

    inferred_pair = _resolve_pair(pair, question)
    intent = _detect_intent(question, normalized_context)

    if intent == "best_signal":
        return _best_signal_answer(question, inferred_pair, timeframe)
    if intent == "explain_signal":
        return _explain_signal_answer(question, inferred_pair, timeframe)
    if intent == "technical_summary":
        return _technical_summary_answer(question, inferred_pair, timeframe)
    if intent == "telegram_candidates":
        return _telegram_candidates_answer(question, timeframe)
    if intent == "risk_check":
        return _risk_check_answer(question, inferred_pair, timeframe)
    if intent == "performance_summary":
        return _performance_summary_answer(question, inferred_pair, timeframe)
    return _general_help_answer(question, inferred_pair, timeframe)


def _detect_intent(question: str, context_type: str) -> str:
    text = question.lower()
    if context_type == "performance" or "performance" in text or "win rate" in text:
        return "performance_summary"
    if context_type == "telegram" or "telegram" in text or "send to telegram" in text:
        return "telegram_candidates"
    if context_type == "technical" or "technical summary" in text or "technical" in text:
        return "technical_summary"
    if "best signal" in text or "top signal" in text or "best setup" in text:
        return "best_signal"
    if context_type == "signal" or "why is" in text or "explain" in text:
        return "explain_signal"
    if "risk" in text or "safe" in text or "safer" in text:
        return "risk_check"
    if context_type == "scanner":
        return "best_signal"
    return "general_help"


def _best_signal_answer(question: str, pair: Optional[str], timeframe: str) -> dict[str, Any]:
    scanner_raw, scanner_meta = signal_engine_cache.get_or_refresh(
        "scanner",
        f"copilot:{timeframe}",
        ttl_seconds=ENDPOINT_TTLS["scanner"],
        throttle_seconds=10,
        loader=lambda: scan_market(timeframe=timeframe),
    )
    scanner = with_cache_metadata(scanner_raw, scanner_meta)
    opportunities = scanner["opportunities"]
    if pair:
        opportunities = [item for item in opportunities if item["pair"] == pair]
    top = next((item for item in opportunities if item["status"] in {STATUS_ACTIVE, STATUS_WATCHLIST}), None)
    if top is None:
        answer = "No active or watchlist signal is currently available for the selected filters."
        supporting_data = {"scanner": scanner, "top_signal": None}
        suggested = ["Try another timeframe.", "Review the technical summary before taking action."]
    else:
        answer = (
            f"The top signal is {top['pair']} {top['direction']} on {timeframe}. "
            f"It is {top['signal_strength']} with {top['confidence']}% confidence, "
            f"{top['risk_level']} risk and status {top['status']}."
        )
        supporting_data = {"scanner": scanner, "top_signal": top}
        suggested = ["Open the signal detail view.", "Check stop loss and take profit levels before publishing or trading."]
    return _response("best_signal", answer, pair, timeframe, supporting_data, suggested)


def _explain_signal_answer(question: str, pair: Optional[str], timeframe: str) -> dict[str, Any]:
    selected_pair = pair or _default_pair()
    signal = get_signal(pair=selected_pair, timeframe=timeframe)
    breakdown = signal.get("scoring_breakdown", {})
    answer = (
        f"{signal['pair']} is {signal['direction']} with strength {signal['signal_strength']} "
        f"and {signal['confidence']}% confidence. Status is {signal['status']}. "
        f"Scoring components include trend {breakdown.get('trend_score', 0)}, moving average "
        f"{breakdown.get('moving_average_score', 0)}, indicators {breakdown.get('indicator_score', 0)}, "
        f"momentum {breakdown.get('momentum_score', 0)} and volatility quality {breakdown.get('volatility_quality_score', 0)}. "
        f"Trade plan: entry {signal.get('entry')}, stop loss {signal.get('stop_loss')}, "
        f"TP1 {signal.get('take_profit_1')}, TP2 {signal.get('take_profit_2')}."
    )
    suggested = ["Review warnings before entry.", "Use the technical summary to confirm broader bias."]
    return _response("explain_signal", answer, signal["pair"], timeframe, {"signal": signal}, suggested)


def _technical_summary_answer(question: str, pair: Optional[str], timeframe: str) -> dict[str, Any]:
    selected_pair = pair or _default_pair()
    summary_raw, summary_meta = signal_engine_cache.get_or_refresh(
        "technical_summary",
        f"copilot:{selected_pair}:{timeframe}",
        ttl_seconds=ENDPOINT_TTLS["technical_summary"],
        throttle_seconds=10,
        loader=lambda: get_technical_summary(pair=selected_pair, timeframe=timeframe),
    )
    summary = with_cache_metadata(summary_raw, summary_meta)
    multi = get_multi_timeframe_summary(pair=selected_pair)
    matrix = get_technical_matrix(pair=selected_pair)
    answer = (
        f"{summary['pair']} {timeframe} technical summary is {summary['overall_summary']}. "
        f"Moving averages are {summary['moving_average_summary']} and indicators are {summary['indicator_summary']}. "
        f"Multi-timeframe bias is {multi['multi_timeframe_bias']}."
    )
    suggested = ["Compare the selected timeframe with the multi-timeframe bias.", "Check signal confidence before acting."]
    return _response("technical_summary", answer, summary["pair"], timeframe, {"summary": summary, "multi_timeframe": multi, "technical_matrix": matrix}, suggested)


def _telegram_candidates_answer(question: str, timeframe: str) -> dict[str, Any]:
    signals = [signal for signal in get_signals() if signal.get("publish_eligible")]
    answer = (
        f"There are {len(signals)} publish-eligible signals. "
        "Eligible signals are ACTIVE, high-confidence, strong-direction setups with complete trade levels."
    )
    candidates = [
        {
            "signal_id": signal["signal_id"],
            "pair": signal["pair"],
            "timeframe": signal["timeframe"],
            "direction": signal["direction"],
            "confidence": signal["confidence"],
            "quality_grade": signal["quality_grade"],
        }
        for signal in signals
    ]
    suggested = ["Send only after manual review.", "Confirm spread and current price before publishing."]
    return _response("telegram_candidates", answer, None, timeframe, {"candidates": candidates}, suggested)


def _risk_check_answer(question: str, pair: Optional[str], timeframe: str) -> dict[str, Any]:
    selected_pair = pair or _default_pair()
    signal = get_signal(pair=selected_pair, timeframe=timeframe)
    stop_distance = _stop_distance(signal)
    risk_level = _risk_level(signal)
    answer = (
        f"{signal['pair']} risk check: status {signal['status']}, confidence {signal['confidence']}%, "
        f"risk level {risk_level}, outcome status {signal.get('outcome_status')}. "
        f"Stop-loss distance is {stop_distance}. Warnings: {'; '.join(signal.get('warnings') or ['None'])}."
    )
    suggested = ["Avoid no-trade signals.", "Keep risk per trade controlled and respect invalidation levels."]
    return _response("risk_check", answer, signal["pair"], timeframe, {"signal": signal, "risk_level": risk_level, "stop_loss_distance": stop_distance}, suggested)


def _performance_summary_answer(question: str, pair: Optional[str], timeframe: str) -> dict[str, Any]:
    performance = get_history_performance()
    answer = (
        f"Recorded signal history has {performance['total_signals']} signals, "
        f"{performance['win_rate']}% win rate, {performance['average_confidence']}% average confidence "
        f"and {performance['telegram_sent_count']} Telegram-published signals."
    )
    suggested = ["Review performance by pair and timeframe.", "Treat history metrics as indicative until verified live execution data exists."]
    return _response("performance_summary", answer, pair, timeframe, {"performance": performance}, suggested)


def _general_help_answer(question: str, pair: Optional[str], timeframe: str) -> dict[str, Any]:
    answer = (
        "I can explain the best current signal, a specific pair signal, technical summaries, "
        "Telegram publish candidates, risk checks and recorded performance metrics."
    )
    suggested = [
        "Ask: best signal right now.",
        "Ask: why is EURUSD sell?",
        "Ask: technical summary for GBPJPY.",
        "Ask: what can I send to Telegram?",
    ]
    return _response("general_help", answer, pair, timeframe, {"capabilities": suggested}, suggested)


def _response(
    intent: str,
    answer: str,
    pair: Optional[str],
    timeframe: Optional[str],
    supporting_data: dict[str, Any],
    suggested_actions: list[str],
) -> dict[str, Any]:
    data_context = _data_context(supporting_data)
    if _context_requires_rescan(data_context, supporting_data):
        answer = "Data is stale/incomplete. Re-scan before acting. " + answer
    return {
        "answer": answer,
        "intent": intent,
        "pair": pair,
        "timeframe": timeframe,
        "supporting_data": supporting_data,
        "data_context": data_context,
        "suggested_actions": suggested_actions,
        "disclaimer": COPILOT_DISCLAIMER,
    }


def _data_context(supporting_data: dict[str, Any]) -> dict[str, Any]:
    return {
        "signal_data": _context_item(supporting_data.get("signal") or supporting_data.get("top_signal")),
        "broker_quote": _quote_context(supporting_data),
        "technical_summary": _context_item(supporting_data.get("summary")),
        "scanner": _context_item(supporting_data.get("scanner")),
        "journal": _context_item(supporting_data.get("performance")),
    }


def _context_item(payload: Any) -> dict[str, Any]:
    if isinstance(payload, dict):
        return {
            "source": payload.get("source", "live"),
            "last_refreshed_at": payload.get("last_refreshed_at"),
            "cache_age_seconds": payload.get("cache_age_seconds", 0),
            "stale": bool(payload.get("stale", False)),
        }
    return {"source": "unavailable", "last_refreshed_at": None, "cache_age_seconds": None, "stale": False}


def _quote_context(supporting_data: dict[str, Any]) -> dict[str, Any]:
    signal = supporting_data.get("signal") or supporting_data.get("top_signal") or {}
    if isinstance(signal, dict):
        return {
            "source": signal.get("quote_source") or signal.get("price_source") or "live",
            "last_refreshed_at": signal.get("quote_time"),
            "cache_age_seconds": signal.get("quote_cache_age_seconds", signal.get("quote_age_seconds", 0)),
            "stale": bool(signal.get("stale_quote", signal.get("quote_fresh") is False)),
        }
    return {"source": "unavailable", "last_refreshed_at": None, "cache_age_seconds": None, "stale": False}


def _context_requires_rescan(data_context: dict[str, Any], supporting_data: dict[str, Any]) -> bool:
    if any(item.get("stale") for item in data_context.values()):
        return True
    matrix = supporting_data.get("technical_matrix") or {}
    return bool(matrix.get("partial") or any(not row.get("data_available", True) for row in matrix.get("matrix", [])))


def _resolve_pair(pair: Optional[str], question: str) -> Optional[str]:
    if pair:
        return _normalize_pair(pair)
    normalized_question = question.replace("/", "").replace("_", "").upper()
    for supported_pair in SUPPORTED_PAIRS:
        if supported_pair in normalized_question:
            return supported_pair
    return None


def _normalize_pair(pair: str) -> str:
    normalized = pair.replace("/", "").replace("_", "").upper()
    if normalized not in SUPPORTED_PAIRS:
        supported = ", ".join(SUPPORTED_PAIRS)
        raise CopilotValidationError(f"Unsupported pair '{pair}'. Supported pairs: {supported}.")
    return normalized


def _default_pair() -> str:
    return SUPPORTED_PAIRS[0]


def _risk_level(signal: dict[str, Any]) -> str:
    if signal["status"] == "NO_TRADE":
        return "HIGH"
    if signal.get("risk_reward") is None:
        return "HIGH"
    return "LOW" if signal["confidence"] >= 80 else "MEDIUM" if signal["confidence"] >= 60 else "HIGH"


def _stop_distance(signal: dict[str, Any]) -> str:
    entry = signal.get("entry")
    stop_loss = signal.get("stop_loss")
    if entry is None or stop_loss is None:
        return "not available"
    return str(round(abs(float(entry) - float(stop_loss)), 5))
