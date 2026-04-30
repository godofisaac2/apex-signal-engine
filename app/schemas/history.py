from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel


HISTORY_PERFORMANCE_DISCLAIMER = (
    "Performance metrics are based on recorded/generated signals and simulated outcome tracking unless connected to verified live execution data."
)


class SignalHistoryRecord(BaseModel):
    signal_id: str
    pair: str
    timeframe: str
    direction: str
    signal_strength: str
    confidence: int
    quality_grade: str
    status: str
    publish_eligible: bool
    outcome_status: str
    entry: Optional[float]
    stop_loss: Optional[float]
    take_profit_1: Optional[float]
    take_profit_2: Optional[float]
    created_at: str
    updated_at: str
    sent_to_telegram: bool = False
    telegram_sent_at: Optional[str] = None
    telegram_status: Optional[str] = None
    warnings: List[str]


class SignalHistoryListResponse(BaseModel):
    count: int
    signals: List[SignalHistoryRecord]


class HistorySummaryBucket(BaseModel):
    total_signals: int
    active_signals: int
    watchlist_signals: int
    no_trade_signals: int
    telegram_sent_count: int
    wins: int
    losses: int
    open_signals: int
    win_rate: float
    average_confidence: float


class HistoryPerformanceResponse(BaseModel):
    total_signals: int
    active_signals: int
    watchlist_signals: int
    no_trade_signals: int
    telegram_sent_count: int
    wins: int
    losses: int
    open_signals: int
    win_rate: float
    average_confidence: float
    by_pair: Dict[str, HistorySummaryBucket]
    by_timeframe: Dict[str, HistorySummaryBucket]
    by_direction: Dict[str, HistorySummaryBucket]
    by_quality_grade: Dict[str, HistorySummaryBucket]
    disclaimer: str = HISTORY_PERFORMANCE_DISCLAIMER
