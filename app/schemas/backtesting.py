from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel


class BacktestRequest(BaseModel):
    pair: Optional[str] = None
    timeframe: str = "1h"
    periods: int = 250
    min_confidence: Optional[int] = None
    direction: Optional[str] = None
    include_no_trade: bool = False


class BacktestSampleTrade(BaseModel):
    signal_id: str
    pair: str
    direction: str
    confidence: int
    entry: Optional[float]
    stop_loss: Optional[float]
    take_profit_1: Optional[float]
    take_profit_2: Optional[float]
    outcome_status: str


class BacktestSummaryBucket(BaseModel):
    total_signals: int
    active_signals: int
    watchlist_signals: int
    no_trade_count: int
    wins: int
    losses: int
    expired: int
    win_rate: float
    average_confidence: float
    profit_factor: float


class BacktestResponse(BaseModel):
    pair: str
    timeframe: str
    periods: int
    total_signals: int
    active_signals: int
    watchlist_signals: int
    no_trade_count: int
    wins: int
    losses: int
    expired: int
    win_rate: float
    average_confidence: float
    profit_factor: float
    max_drawdown: float
    by_pair: Dict[str, BacktestSummaryBucket]
    by_timeframe: Dict[str, BacktestSummaryBucket]
    sample_trades: List[BacktestSampleTrade]
    disclaimer: str
