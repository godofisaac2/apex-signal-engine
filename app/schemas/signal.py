from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel


class SignalResponse(BaseModel):
    signal_id: str
    pair: str
    timeframe: str
    price: Optional[float]
    direction: str
    signal_strength: str
    confidence: float
    entry: Optional[float]
    stop_loss: Optional[float]
    take_profit_1: Optional[float]
    take_profit_2: Optional[float]
    risk_reward: Optional[float]
    reasons: List[str]
    invalidation: str
    status: str


class SignalsResponse(BaseModel):
    count: int
    signals: List[SignalResponse]
