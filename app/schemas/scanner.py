from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel


class ScannerItem(BaseModel):
    pair: str
    direction: str
    confidence: float
    signal_strength: str
    price: Optional[float]
    risk_level: str
    status: str


class ScannerResponse(BaseModel):
    timeframe: str
    direction: Optional[str]
    min_confidence: Optional[int]
    count: int
    opportunities: List[ScannerItem]
