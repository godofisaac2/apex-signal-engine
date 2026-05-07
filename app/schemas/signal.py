from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel


class SignalResponse(BaseModel):
    signal_id: str
    pair: str
    timeframe: str
    timeframe_role: Optional[str] = None
    primary_setup_timeframe: Optional[str] = None
    bias_timeframe: Optional[str] = None
    entry_confirmation_timeframe: Optional[str] = None
    price: Optional[float]
    direction: str
    signal_strength: str
    confidence: int
    entry: Optional[float]
    stop_loss: Optional[float]
    take_profit_1: Optional[float]
    take_profit_2: Optional[float]
    risk_reward: Optional[str]
    risk_reward_tp1: Optional[str] = None
    risk_reward_tp2: Optional[str] = None
    risk_reward_target: Optional[str] = None
    reason: Optional[List[str]] = None
    reasons: List[str]
    invalidation: str
    status: str
    outcome_status: str
    scoring_breakdown: Dict[str, int]
    quality_grade: str
    publish_eligible: bool
    qa_status: str
    conflict_count: int
    severe_conflict: bool
    late_entry_warning: bool
    confidence_band: str
    publish_blockers: List[str]
    warnings: List[str]
    data_available: bool = True
    live_bid: Optional[float] = None
    live_ask: Optional[float] = None
    live_mid: Optional[float] = None
    spread: Optional[float] = None
    spread_pips: Optional[float] = None
    spread_points: Optional[float] = None
    xau_spread_points: Optional[float] = None
    spread_unit: Optional[str] = None
    normalized_spread: Optional[float] = None
    spread_status: Optional[str] = None
    price_reconciliation_status: Optional[str] = None
    price_deviation_pips: Optional[float] = None
    price_reconciliation_warning: Optional[str] = None
    tradable: bool = False
    price_source: Optional[str] = None
    broker_tick: bool = False
    quote_time: Optional[str] = None
    broker_time: Optional[str] = None
    quote_age_seconds: Optional[float] = None
    quote_fresh: Optional[bool] = None
    market_open: Optional[bool] = None
    quote_status: Optional[str] = None
    quote_reason: Optional[str] = None
    quote_error_type: Optional[str] = None
    generated_at: Optional[str] = None
    candle_timestamp: Optional[str] = None
    latest_candle_timestamp: Optional[str] = None
    candle_age_seconds: Optional[float] = None
    freshness_threshold_seconds: Optional[int] = None
    candle_fresh: Optional[bool] = None
    stale_analysis: Optional[bool] = None
    analysis_fresh: Optional[bool] = None
    data_status: Optional[str] = None
    final_decision: Optional[Dict[str, Any]] = None


class SignalsResponse(BaseModel):
    count: int
    signals: List[SignalResponse]
    final_decisions: Optional[Dict[str, Dict[str, Any]]] = None
    timeframe_roles: Optional[Dict[str, str]] = None
    source: Optional[str] = None
    cache_age_seconds: Optional[float] = None
    last_refreshed_at: Optional[str] = None
    stale: Optional[bool] = None
    cache_status: Optional[str] = None
    warning: Optional[str] = None
