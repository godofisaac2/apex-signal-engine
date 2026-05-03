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
    confidence_band: str
    qa_status: str
    publish_eligible: bool
    publish_blockers: List[str]
    conflict_count: int
    severe_conflict: bool
    late_entry_warning: bool
    spread_status: Optional[str] = None
    spread_pips: Optional[float] = None
    spread_points: Optional[float] = None
    xau_spread_points: Optional[float] = None
    spread_unit: Optional[str] = None
    normalized_spread: Optional[float] = None
    price_reconciliation_status: Optional[str] = None
    tradable: bool = False
    price_source: Optional[str] = None
    broker_tick: bool = False
    quote_fresh: Optional[bool] = None
    market_open: Optional[bool] = None
    quote_status: Optional[str] = None
    quality_grade: str
    data_available: bool = True


class ScannerResponse(BaseModel):
    timeframe: str
    direction: Optional[str]
    min_confidence: Optional[int]
    count: int
    opportunities: List[ScannerItem]
