from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel


class ScannerItem(BaseModel):
    pair: str
    direction: str
    confidence: int
    signal_strength: str
    price: Optional[float]
    risk_level: str
    status: str
    data_available: bool = True


class ScannerResponse(BaseModel):
    timeframe: str
    direction: Optional[str]
    min_confidence: Optional[int]
    count: int
    opportunities: List[ScannerItem]
