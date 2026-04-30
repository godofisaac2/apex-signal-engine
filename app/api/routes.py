from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query
import pandas as pd

from app.services.indicator_service import calculate_indicators
from app.services.market_data_service import (
    DEFAULT_CANDLE_LIMIT,
    MIN_CANDLES_PER_SERIES,
    MarketDataValidationError,
    get_candles,
    get_supported_pairs,
    get_supported_timeframes,
)
from app.schemas.indicator import IndicatorResponse
from app.schemas.market import CandlesResponse, PairsResponse
from app.schemas.scanner import ScannerResponse
from app.schemas.signal import SignalResponse, SignalsResponse
from app.schemas.technical_summary import MultiTimeframeTechnicalSummaryResponse, TechnicalSummaryResponse
from app.services.scanner_service import ScannerValidationError, scan_market
from app.services.signal_service import SignalNotFoundError, get_signal_by_id, get_signals
from app.services.technical_summary_service import get_multi_timeframe_summary, get_technical_summary

router = APIRouter()


@router.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "healthy", "service": "apex-ai-signal-engine"}


@router.get("/pairs", response_model=PairsResponse)
def supported_pairs() -> dict[str, list[str]]:
    return {"pairs": get_supported_pairs()}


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


@router.get("/technical-summary/{pair}", response_model=TechnicalSummaryResponse)
def technical_summary(pair: str, timeframe: str = Query(default="1h")) -> dict[str, Any]:
    try:
        return get_technical_summary(pair=pair, timeframe=timeframe)
    except MarketDataValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/technical-summary/{pair}/multi-timeframe", response_model=MultiTimeframeTechnicalSummaryResponse)
def multi_timeframe_technical_summary(pair: str) -> dict[str, Any]:
    try:
        return get_multi_timeframe_summary(pair=pair)
    except MarketDataValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/signals", response_model=SignalsResponse)
def signals() -> dict[str, Any]:
    signal_data = get_signals()
    return {
        "count": len(signal_data),
        "signals": signal_data,
    }


@router.get("/signals/{signal_id}", response_model=SignalResponse)
def signal(signal_id: str) -> dict[str, Any]:
    try:
        return get_signal_by_id(signal_id)
    except SignalNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/scanner", response_model=ScannerResponse)
def scanner(
    timeframe: str = Query(default="1h"),
    direction: Optional[str] = Query(default=None),
    min_confidence: Optional[int] = Query(default=None),
) -> dict[str, Any]:
    try:
        return scan_market(
            timeframe=timeframe,
            direction=direction,
            min_confidence=min_confidence,
        )
    except (MarketDataValidationError, ScannerValidationError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
