from __future__ import annotations

from typing import Any, List, Optional

from pydantic import BaseModel, ConfigDict


class OutcomeEvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    signal: Optional[dict[str, Any]] = None
    signal_id: Optional[str] = None
    current_price: Optional[float] = None


class SignalOutcomeResponse(BaseModel):
    signal_id: str
    pair: str
    timeframe: str
    direction: str
    entry: Optional[float]
    stop_loss: Optional[float]
    take_profit_1: Optional[float]
    take_profit_2: Optional[float]
    created_at: Optional[str]
    expires_at: Optional[str]
    current_price: Optional[float]
    outcome_status: str


class SignalOutcomesResponse(BaseModel):
    count: int
    outcomes: List[SignalOutcomeResponse]
