from __future__ import annotations

from typing import List

from pydantic import BaseModel


class Candle(BaseModel):
    timestamp: str
    open: float
    high: float
    low: float
    close: float


class PairsResponse(BaseModel):
    pairs: List[str]


class CandlesResponse(BaseModel):
    pair: str
    timeframe: str
    limit: int
    supported_timeframes: List[str]
    candles: List[Candle]
