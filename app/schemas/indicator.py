from __future__ import annotations

from typing import Optional

from pydantic import BaseModel


class MacdValue(BaseModel):
    value: Optional[float]
    signal: Optional[float]
    histogram: Optional[float]


class StochasticValue(BaseModel):
    k: Optional[float]
    d: Optional[float]


class IndicatorResponse(BaseModel):
    pair: str
    timeframe: str
    calculated_timestamp: str
    latest_close: Optional[float]
    sma: Optional[float]
    ema: Optional[float]
    rsi: Optional[float]
    macd: MacdValue
    atr: Optional[float]
    stochastic: StochasticValue
    adx: Optional[float]
