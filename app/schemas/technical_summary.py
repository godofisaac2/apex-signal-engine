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
    reasons: TechnicalSummaryReasons


class MultiTimeframeTechnicalSummaryResponse(BaseModel):
    pair: str
    timeframes: Dict[str, TechnicalSummaryResponse]
