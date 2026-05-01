from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel


class BacktestRequest(BaseModel):
    pair: Optional[str] = None
    timeframe: str = "1h"
    periods: int = 250
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    strategy: Optional[str] = None
    initial_balance: Optional[float] = None
    risk_per_trade: Optional[float] = None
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
    r_multiple: Optional[float] = None
    pnl: Optional[float] = None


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
    data_source: str
    fallback: bool
    candle_count: int
    strategy: Optional[str] = None
    initial_balance: float
    risk_per_trade: float
    net_pnl: float
    total_signals: int
    total_trades: int
    active_signals: int
    watchlist_signals: int
    no_trade_count: int
    wins: int
    winning_trades: int
    losses: int
    losing_trades: int
    loss_rate: float
    expired: int
    win_rate: float
    average_confidence: float
    profit_factor: float
    max_drawdown: float
    average_risk_reward: float
    expectancy: float
    equity_curve: List[float]
    trades: List[BacktestSampleTrade]
    by_pair: Dict[str, BacktestSummaryBucket]
    by_timeframe: Dict[str, BacktestSummaryBucket]
    sample_trades: List[BacktestSampleTrade]
    disclaimer: str
