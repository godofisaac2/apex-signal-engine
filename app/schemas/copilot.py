from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel


COPILOT_DISCLAIMER = "Apex AI Co-Pilot provides decision-support analysis only and does not guarantee trading outcomes."


class CopilotAskRequest(BaseModel):
    question: str
    pair: Optional[str] = None
    timeframe: str = "1h"
    context_type: Optional[str] = "general"


class CopilotAskResponse(BaseModel):
    answer: str
    intent: str
    pair: Optional[str]
    timeframe: Optional[str]
    supporting_data: Dict[str, Any]
    data_context: Dict[str, Any]
    suggested_actions: List[str]
    disclaimer: str = COPILOT_DISCLAIMER
