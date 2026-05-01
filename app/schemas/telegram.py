from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, ConfigDict


class TelegramSignalRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    signal_id: Optional[str] = None
    signal: Optional[dict[str, Any]] = None


class TelegramSendSignalResponse(BaseModel):
    success: bool
    dry_run: bool
    message: str
    telegram_response: Optional[dict[str, Any]] = None
    error: Optional[str] = None
    publish_blockers: list[str] = []
