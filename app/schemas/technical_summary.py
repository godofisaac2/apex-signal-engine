from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class TechnicalSummaryReasons(BaseModel):
    moving_average: List[str]
    indicators: List[str]
    overall: List[str]


class TechnicalSummaryResponse(BaseModel):
    pair: str
    timeframe: str
    timeframe_role: Optional[str] = None
    primary_setup_timeframe: Optional[str] = None
    bias_timeframe: Optional[str] = None
    entry_confirmation_timeframe: Optional[str] = None
    timeframe_roles: Optional[Dict[str, str]] = None
    data_available: Optional[bool] = True
    primary_timeframe: Optional[str] = None
    current_price: Optional[float] = None
    calculated_timestamp: str
    latest_close: Optional[float]
    entry: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit_1: Optional[float] = None
    take_profit_2: Optional[float] = None
    risk_reward: Optional[str] = None
    moving_average_summary: str
    indicator_summary: str
    overall_summary: str
    score: int
    confidence: int
    confidence_band: Optional[str] = None
    primary_signal_confidence: Optional[int] = None
    primary_signal_qa_status: Optional[str] = None
    mtf_adjusted_confidence: Optional[int] = None
    mtf_decision: Optional[str] = None
    conflict_count: Optional[int] = None
    severe_conflict: Optional[bool] = None
    late_entry_warning: Optional[bool] = None
    publish_blockers: List[str] = Field(default_factory=list)
    publish_eligible: Optional[bool] = None
    quality_grade: Optional[str] = None
    scoring_breakdown: Dict[str, int]
    reasons: TechnicalSummaryReasons
    timeframe_breakdown: List[Dict[str, Any]] = Field(default_factory=list)
    lower_timeframe_bias: Optional[str] = None
    higher_timeframe_bias: Optional[str] = None
    alignment_score: Optional[int] = None
    mtf_conflict: Optional[bool] = None
    decision: Optional[str] = None
    decision_reason: Optional[str] = None
    recommended_action: Optional[str] = None
    risk_notes: List[str] = Field(default_factory=list)
    invalidation_level: Optional[float] = None
    summary: Optional[str] = None
    what_this_means: Optional[str] = None
    key_risks: List[str] = Field(default_factory=list)
    next_confirmation_to_watch: Optional[str] = None
    tradability: Dict[str, Any] = Field(default_factory=dict)
    final_decision: Optional[Dict[str, Any]] = None
    partial: Optional[bool] = None
    warnings: List[Dict[str, Any]] = Field(default_factory=list)
    source: Optional[str] = None
    cache_age_seconds: Optional[float] = None
    last_refreshed_at: Optional[str] = None
    stale: Optional[bool] = None
    cache_status: Optional[str] = None
    warning: Optional[str] = None


class MultiTimeframeTechnicalSummaryRow(BaseModel):
    timeframe: str
    timeframe_role: Optional[str] = None
    data_available: Optional[bool] = True
    status: Optional[str] = None
    overall_summary: str
    moving_average_summary: str
    indicator_summary: str
    score: int
    confidence: Optional[int] = None
    raw_confidence: Optional[int] = None
    confidence_band: Optional[str] = None
    qa_status: Optional[str] = None
    conflict_count: Optional[int] = None
    severe_conflict: Optional[bool] = None
    late_entry_warning: Optional[bool] = None
    publish_blockers: List[str] = Field(default_factory=list)
    publish_eligible: Optional[bool] = None
    quality_grade: Optional[str] = None
    direction: Optional[str] = None
    bias: Optional[str] = None
    trend_state: Optional[str] = None
    momentum_state: Optional[str] = None
    volatility_state: Optional[str] = None
    signal_strength: Optional[str] = None


class MultiTimeframeTechnicalSummaryResponse(BaseModel):
    pair: str
    rows: List[MultiTimeframeTechnicalSummaryRow]
    multi_timeframe_bias: str
    partial: Optional[bool] = None
    warnings: List[Dict[str, Any]] = Field(default_factory=list)
