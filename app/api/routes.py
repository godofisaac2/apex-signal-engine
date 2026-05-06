from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query
import pandas as pd

from app.core.config import settings
from app.services.indicator_service import calculate_indicators
from app.services.market_data_service import (
    DEFAULT_CANDLE_LIMIT,
    MIN_CANDLES_PER_SERIES,
    MarketDataValidationError,
    get_candles,
    get_deep_health_status,
    get_market_data_status,
    get_supported_pairs,
    get_supported_timeframes,
)
from app.schemas.backtesting import BacktestRequest, BacktestResponse
from app.schemas.copilot import CopilotAskRequest, CopilotAskResponse
from app.schemas.history import HistoryPerformanceResponse, SignalHistoryListResponse, SignalHistoryRecord
from app.schemas.indicator import IndicatorResponse
from app.schemas.market import CandlesResponse, PairsResponse
from app.schemas.outcome import OutcomeEvaluateRequest, SignalOutcomeResponse, SignalOutcomesResponse
from app.schemas.scanner import ScannerResponse
from app.schemas.signal import SignalResponse, SignalsResponse
from app.schemas.telegram import TelegramSendSignalResponse, TelegramSignalRequest
from app.schemas.technical_summary import MultiTimeframeTechnicalSummaryResponse, TechnicalSummaryResponse
from app.services.backtesting_service import BacktestValidationError, run_backtest, run_default_summary
from app.services.copilot_service import CopilotValidationError, answer_question
from app.services.outcome_service import (
    OutcomeNotFoundError,
    OutcomeValidationError,
    evaluate_signal_payload,
    get_tracked_outcome,
    get_tracked_outcomes,
)
from app.services.price_reconciliation_service import reconcile_latest_price
from app.services.scanner_service import ScannerValidationError, scan_market
from app.services.signal_history_service import (
    SignalHistoryNotFoundError,
    get_history_performance,
    get_signal_history,
    list_signal_history,
    mark_signal_sent_to_telegram,
    record_signal_history,
    record_signals_history,
)
from app.services.signal_service import SignalNotFoundError, get_signal_by_id, get_signals
from app.services.telegram_service import TelegramPublishError, send_signal_to_telegram
from app.services.technical_summary_service import get_multi_timeframe_summary, get_technical_summary
from app.services.technical_matrix_service import get_technical_matrix
from app.services.cache_service import ENDPOINT_TTLS, signal_engine_cache, with_cache_metadata
from app.services.final_decision_service import build_final_trade_decision, canonical_trade_signal
from app.services.timeframe_roles import TIMEFRAME_ROLES, timeframe_role

router = APIRouter()


@router.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "healthy", "service": "apex-ai-signal-engine"}


@router.get("/health/deep")
def deep_health_check() -> dict[str, Any]:
    return get_deep_health_status()


@router.get("/pairs", response_model=PairsResponse)
def supported_pairs() -> dict[str, list[str]]:
    try:
        return {"pairs": get_supported_pairs()}
    except MarketDataValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/market-data/status")
def market_data_status() -> dict[str, Any]:
    status = get_market_data_status()
    status["cache_diagnostics"] = signal_engine_cache.diagnostics()
    return status


@router.get("/market-data/reconciliation/{pair}")
def market_data_reconciliation(pair: str, timeframe: str = Query(default="1h")) -> dict[str, Any]:
    try:
        return reconcile_latest_price(pair=pair, timeframe=timeframe)
    except MarketDataValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/candles/{pair}", response_model=CandlesResponse)
def candles(
    pair: str,
    timeframe: str = Query(default="1h"),
    limit: int = Query(default=DEFAULT_CANDLE_LIMIT),
) -> dict[str, Any]:
    try:
        candle_data = get_candles(pair=pair, timeframe=timeframe, limit=limit)
    except MarketDataValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "pair": pair.upper(),
        "timeframe": timeframe,
        "limit": limit,
        "supported_timeframes": get_supported_timeframes(),
        "candles": candle_data,
    }


@router.get("/indicators/{pair}", response_model=IndicatorResponse)
def indicators(pair: str, timeframe: str = Query(default="1h")) -> dict[str, Any]:
    try:
        candle_data = get_candles(
            pair=pair,
            timeframe=timeframe,
            limit=MIN_CANDLES_PER_SERIES,
        )
    except MarketDataValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    latest_indicators = calculate_indicators(pd.DataFrame(candle_data))

    return {
        "pair": pair.upper(),
        "timeframe": timeframe,
        **latest_indicators,
    }


@router.get("/technical-summary", response_model=TechnicalSummaryResponse)
def technical_summary_query(pair: str = Query(default="EURUSD"), timeframe: str = Query(default="1h")) -> dict[str, Any]:
    try:
        payload, meta = signal_engine_cache.get_or_refresh(
            "technical_summary",
            f"{settings.market_data_mode}:{settings.apex_data_base_url}:{pair.upper()}:{timeframe}",
            ttl_seconds=ENDPOINT_TTLS["technical_summary"],
            throttle_seconds=10,
            loader=lambda: get_technical_summary(pair=pair, timeframe=timeframe),
        )
        return with_cache_metadata(payload, meta)
    except MarketDataValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/technical-summary/{pair}", response_model=TechnicalSummaryResponse)
def technical_summary(pair: str, timeframe: str = Query(default="1h")) -> dict[str, Any]:
    try:
        payload, meta = signal_engine_cache.get_or_refresh(
            "technical_summary",
            f"{settings.market_data_mode}:{settings.apex_data_base_url}:{pair.upper()}:{timeframe}",
            ttl_seconds=ENDPOINT_TTLS["technical_summary"],
            throttle_seconds=10,
            loader=lambda: get_technical_summary(pair=pair, timeframe=timeframe),
        )
        return with_cache_metadata(payload, meta)
    except MarketDataValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/technical-summary/{pair}/multi-timeframe", response_model=MultiTimeframeTechnicalSummaryResponse)
def multi_timeframe_technical_summary(pair: str) -> dict[str, Any]:
    try:
        return get_multi_timeframe_summary(pair=pair)
    except MarketDataValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/technical/matrix")
def technical_matrix(pair: str = Query(default="EURUSD")) -> dict[str, Any]:
    try:
        return get_technical_matrix(pair=pair)
    except MarketDataValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/signals", response_model=SignalsResponse)
def signals(
    timeframe: Optional[str] = Query(default=None),
    pair: Optional[str] = Query(default=None),
    limit: Optional[int] = Query(default=None),
) -> dict[str, Any]:
    try:
        signal_data, meta = signal_engine_cache.get_or_refresh(
            "signals",
            f"{settings.market_data_mode}:{settings.apex_data_base_url}:{pair or 'ALL'}:{timeframe or 'ALL'}:{limit or 'default'}",
            ttl_seconds=ENDPOINT_TTLS["signals"],
            throttle_seconds=10,
            loader=lambda: get_signals(pair=pair, timeframe=timeframe, limit=limit),
        )
    except MarketDataValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_signals_history(signal_data)
    decisions = {s["signal_id"]: build_final_trade_decision(s, primary_timeframe=s.get("timeframe", timeframe or "1h")) for s in signal_data}
    signal_data = [{**s, "final_decision": decisions.get(s["signal_id"])} for s in signal_data]
    return {
        "count": len(signal_data),
        "signals": signal_data,
        "final_decisions": decisions,
        "timeframe_roles": dict(TIMEFRAME_ROLES),
        **{k: meta.get(k) for k in ("source", "cache_age_seconds", "last_refreshed_at", "stale", "cache_status", "warning") if k in meta},
    }


@router.get("/signals/{signal_id}", response_model=SignalResponse)
def signal(signal_id: str) -> dict[str, Any]:
    try:
        signal_data = get_signal_by_id(signal_id)
        record_signal_history(signal_data)
        return signal_data
    except SignalNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/scanner", response_model=ScannerResponse)
def scanner(
    timeframe: str = Query(default="1h"),
    direction: Optional[str] = Query(default=None),
    min_confidence: Optional[int] = Query(default=None),
) -> dict[str, Any]:
    try:
        payload, meta = signal_engine_cache.get_or_refresh(
            "scanner",
            f"{settings.market_data_mode}:{settings.apex_data_base_url}:{timeframe}:{direction or 'ANY'}:{min_confidence if min_confidence is not None else 'ANY'}",
            ttl_seconds=ENDPOINT_TTLS["scanner"],
            throttle_seconds=10,
            loader=lambda: scan_market(
                timeframe=timeframe,
                direction=direction,
                min_confidence=min_confidence,
            ),
        )
        payload = dict(payload)
        if meta.get("source") == "cache":
            try:
                record_signals_history(get_signals(timeframe=timeframe))
            except Exception:
                pass
        canonical_by_pair = _canonical_signal_map(timeframe)
        enriched_items = []
        decisions = {}
        for item in payload.get("opportunities", []):
            enriched = _enrich_scanner_item_for_decision(item, canonical_by_pair.get(str(item.get("pair") or "").upper()))
            mtf = _matrix_mtf_for_pair(enriched.get("pair"))
            decision = build_final_trade_decision(enriched, mtf_signals=mtf, primary_timeframe=timeframe)
            key = f"{enriched.get('pair')}:{timeframe}"
            decisions[key] = decision
            enriched_items.append({
                **enriched,
                "final_decision": decision,
                "mtf_confirmation": decision.get("mtf_confirmation"),
                "timeframe_roles": decision.get("timeframe_roles", dict(TIMEFRAME_ROLES)),
                "decision_source": "canonical_enriched" if canonical_by_pair.get(str(item.get("pair") or "").upper()) else "scanner",
                "decision_cache_age_seconds": meta.get("cache_age_seconds"),
            })
        payload["opportunities"] = enriched_items
        payload["final_decisions"] = decisions
        payload["timeframe_role"] = timeframe_role(timeframe)
        payload["timeframe_roles"] = dict(TIMEFRAME_ROLES)
        return with_cache_metadata(payload, meta)
    except (MarketDataValidationError, ScannerValidationError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _canonical_signal_map(timeframe: str) -> dict[str, dict[str, Any]]:
    try:
        return {str(sig.get("pair") or "").upper(): sig for sig in get_signals(timeframe=timeframe)}
    except Exception:
        return {}


def _enrich_scanner_item_for_decision(item: dict[str, Any], canonical: dict[str, Any] | None) -> dict[str, Any]:
    out = dict(item or {})
    if canonical:
        for key in ("entry", "stop_loss", "take_profit_1", "take_profit_2", "risk_reward"):
            if out.get(key) in (None, "", 0, 0.0):
                out[key] = canonical.get(key)
    return out


def _matrix_mtf_for_pair(pair: str | None) -> dict[str, dict[str, Any]]:
    if not pair:
        return {}
    try:
        matrix = get_technical_matrix(pair=pair)
    except Exception:
        return {}
    rows = {}
    for row in matrix.get("matrix", []):
        tf = row.get("timeframe")
        if tf not in {"15m", "1h", "4h", "1d"}:
            continue
        rows[tf] = {
            **canonical_trade_signal(row),
            "pair": pair,
            "timeframe": tf,
            "direction": _direction_from_matrix_summary(row.get("summary")),
            "data_available": row.get("data_available", False),
        }
    return rows


def _direction_from_matrix_summary(summary: str | None) -> str:
    text = str(summary or "").upper()
    if "BUY" in text:
        return "BUY"
    if "SELL" in text:
        return "SELL"
    return "NEUTRAL"


@router.post("/copilot/ask", response_model=CopilotAskResponse)
def copilot_ask(payload: CopilotAskRequest) -> dict[str, Any]:
    try:
        return answer_question(
            question=payload.question,
            pair=payload.pair,
            timeframe=payload.timeframe,
            context_type=payload.context_type,
        )
    except (CopilotValidationError, MarketDataValidationError, ScannerValidationError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/backtest", response_model=BacktestResponse)
def backtest(payload: BacktestRequest) -> dict[str, Any]:
    try:
        return run_backtest(
            pair=payload.pair,
            timeframe=payload.timeframe,
            periods=payload.periods,
            start_date=payload.start_date,
            end_date=payload.end_date,
            strategy=payload.strategy,
            initial_balance=payload.initial_balance,
            risk_per_trade=payload.risk_per_trade,
            min_confidence=payload.min_confidence,
            direction=payload.direction,
            include_no_trade=payload.include_no_trade,
        )
    except (BacktestValidationError, MarketDataValidationError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/backtest/summary", response_model=BacktestResponse)
def backtest_summary() -> dict[str, Any]:
    try:
        return run_default_summary()
    except (BacktestValidationError, MarketDataValidationError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/history/signals", response_model=SignalHistoryListResponse)
def history_signals(
    pair: Optional[str] = Query(default=None),
    timeframe: Optional[str] = Query(default=None),
    direction: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    outcome_status: Optional[str] = Query(default=None),
    sent_to_telegram: Optional[bool] = Query(default=None),
    limit: int = Query(default=100),
) -> dict[str, Any]:
    signal_data = list_signal_history(
        pair=pair,
        timeframe=timeframe,
        direction=direction,
        status=status,
        outcome_status=outcome_status,
        sent_to_telegram=sent_to_telegram,
        limit=limit,
    )
    return {
        "count": len(signal_data),
        "signals": signal_data,
    }


@router.get("/history/signals/{signal_id}", response_model=SignalHistoryRecord)
def history_signal(signal_id: str) -> dict[str, Any]:
    try:
        return get_signal_history(signal_id)
    except SignalHistoryNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/history/performance", response_model=HistoryPerformanceResponse)
def history_performance() -> dict[str, Any]:
    return get_history_performance()


@router.get("/outcomes", response_model=SignalOutcomesResponse)
def outcomes() -> dict[str, Any]:
    outcome_data = get_tracked_outcomes()
    return {
        "count": len(outcome_data),
        "outcomes": outcome_data,
    }


@router.post("/outcomes/evaluate", response_model=SignalOutcomeResponse)
def evaluate_outcome(payload: OutcomeEvaluateRequest) -> dict[str, Any]:
    try:
        return evaluate_signal_payload(payload)
    except (MarketDataValidationError, OutcomeValidationError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except SignalNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/outcomes/{signal_id}", response_model=SignalOutcomeResponse)
def outcome(signal_id: str) -> dict[str, Any]:
    try:
        return get_tracked_outcome(signal_id)
    except OutcomeNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/telegram/send-signal", response_model=TelegramSendSignalResponse)
def telegram_send_signal(payload: TelegramSignalRequest) -> dict[str, Any]:
    signal_payload = _extract_signal_payload(payload)
    try:
        result = send_signal_to_telegram(signal_payload)
        if result.get("success"):
            mark_signal_sent_to_telegram(signal_payload, dry_run=bool(result.get("dry_run")))
        return result
    except TelegramPublishError as exc:
        return {
            "success": False,
            "dry_run": bool(getattr(settings, "telegram_dry_run", True)),
            "message": "",
            "error": str(exc),
            "publish_blockers": exc.blockers,
            "telegram_response": None,
        }
    except SignalNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _extract_signal_payload(payload: TelegramSignalRequest) -> dict[str, Any]:
    if payload.signal is not None:
        return payload.signal

    body = payload.model_dump(exclude_none=True)
    extra = getattr(payload, "__pydantic_extra__", None) or {}
    full_payload = {**body, **extra}

    signal_fields = {"pair", "timeframe", "direction", "signal_strength", "confidence", "status"}
    if signal_fields & set(full_payload):
        return full_payload

    if payload.signal_id:
        return get_signal_by_id(payload.signal_id)

    raise TelegramPublishError("Request must include either signal_id or a full signal payload.")
