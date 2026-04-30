from __future__ import annotations

import os
from typing import Optional

from dotenv import load_dotenv
from pydantic import BaseModel


load_dotenv()


class Settings(BaseModel):
    app_title: str = "Apex AI Signal Engine"
    api_v1_prefix: str = "/api/v1"
    cors_origins: list[str] = ["*"]
    cors_allow_credentials: bool = False
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    telegram_dry_run: bool = True


def _load_settings() -> Settings:
    cors_origins = os.getenv("APEX_CORS_ORIGINS", "*")
    allow_credentials = os.getenv("APEX_CORS_ALLOW_CREDENTIALS", "false").lower() == "true"
    telegram_dry_run = os.getenv("TELEGRAM_DRY_RUN", "true").lower() in {"1", "true", "yes", "on"}

    return Settings(
        cors_origins=[origin.strip() for origin in cors_origins.split(",") if origin.strip()],
        cors_allow_credentials=allow_credentials,
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN"),
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID"),
        telegram_dry_run=telegram_dry_run,
    )


settings = _load_settings()
