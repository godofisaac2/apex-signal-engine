from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel


class TechnicalSummaryReasons(BaseModel):
    moving_average: List[str]
    indicators: List[str]
    overall: List[str]


class TechnicalSummaryResponse(BaseModel):
    pair: str
    timeframe: str
    calculated_timestamp: str
    latest_close: Optional[float]
    moving_average_summary: str
    indicator_summary: str
    overall_summary: str
    score: int
    confidence: int
    scoring_breakdown: Dict[str, int]
    reasons: TechnicalSummaryReasons


class MultiTimeframeTechnicalSummaryRow(BaseModel):
    timeframe: str
    overall_summary: str
    moving_average_summary: str
    indicator_summary: str
    score: int


class MultiTimeframeTechnicalSummaryResponse(BaseModel):
    pair: str
    rows: List[MultiTimeframeTechnicalSummaryRow]
    multi_timeframe_bias: str
