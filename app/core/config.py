from __future__ import annotations

import os
from typing import Optional

from dotenv import load_dotenv
from pydantic import BaseModel, Field


load_dotenv()


class Settings(BaseModel):
    app_title: str = "Apex AI Signal Engine"
    api_v1_prefix: str = "/api/v1"
    cors_origins: list[str] = ["*"]
    cors_allow_credentials: bool = False
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    telegram_dry_run: bool = True
    market_data_mode: str = "mock"
    market_data_csv_path: Optional[str] = None
    live_data_provider_name: str = "unconfigured"
    live_data_api_key: Optional[str] = None
    live_data_base_url: Optional[str] = None
    live_data_auth_mode: str = "bearer"
    enable_price_reconciliation: bool = False
    reference_data_mode: str = "mock"
    max_price_deviation_pips: float = 3.0
    apex_data_base_url: str = "http://127.0.0.1:8000"
    apex_data_timeout_seconds: float = 15.0
    signal_publish_confidence_threshold: int = 80
    max_spread_thresholds: dict[str, float] = Field(
        default_factory=lambda: {
            "EURUSD": 2.0,
            "GBPUSD": 3.0,
            "USDJPY": 3.0,
            "USDCHF": 3.0,
            "GBPJPY": 5.0,
            "XAUUSD": 50.0,
        }
    )


def _load_settings() -> Settings:
    cors_origins = os.getenv("APEX_CORS_ORIGINS", "*")
    allow_credentials = os.getenv("APEX_CORS_ALLOW_CREDENTIALS", "false").lower() == "true"
    telegram_dry_run = os.getenv("TELEGRAM_DRY_RUN", "true").lower() in {"1", "true", "yes", "on"}
    enable_price_reconciliation = os.getenv("ENABLE_PRICE_RECONCILIATION", "false").lower() in {
        "1",
        "true",
        "yes",
        "on",
    }

    default_spreads = {
        "EURUSD": 2.0,
        "GBPUSD": 3.0,
        "USDJPY": 3.0,
        "USDCHF": 3.0,
        "GBPJPY": 5.0,
        "XAUUSD": 50.0,
    }
    spread_thresholds = {}
    for pair, default in default_spreads.items():
        if pair == "XAUUSD":
            raw_threshold = os.getenv(
                "MAX_SPREAD_POINTS_XAUUSD",
                os.getenv("MAX_SPREAD_XAUUSD", os.getenv("MAX_SPREAD_PIPS_XAUUSD", str(default))),
            )
        else:
            raw_threshold = os.getenv(f"MAX_SPREAD_PIPS_{pair}", os.getenv(f"MAX_SPREAD_{pair}", str(default)))
        spread_thresholds[pair] = float(raw_threshold)

    return Settings(
        cors_origins=[origin.strip() for origin in cors_origins.split(",") if origin.strip()],
        cors_allow_credentials=allow_credentials,
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN"),
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID"),
        telegram_dry_run=telegram_dry_run,
        market_data_mode=os.getenv("MARKET_DATA_MODE", "mock").lower(),
        market_data_csv_path=os.getenv("MARKET_DATA_CSV_PATH"),
        live_data_provider_name=os.getenv("LIVE_DATA_PROVIDER_NAME", "unconfigured"),
        live_data_api_key=os.getenv("LIVE_DATA_API_KEY"),
        live_data_base_url=os.getenv("LIVE_DATA_BASE_URL"),
        live_data_auth_mode=os.getenv("LIVE_DATA_AUTH_MODE", "bearer").lower(),
        enable_price_reconciliation=enable_price_reconciliation,
        reference_data_mode=os.getenv("REFERENCE_DATA_MODE", "mock").lower(),
        max_price_deviation_pips=float(os.getenv("MAX_PRICE_DEVIATION_PIPS", "3")),
        apex_data_base_url=os.getenv("APEX_DATA_BASE_URL", "http://127.0.0.1:8000"),
        apex_data_timeout_seconds=float(os.getenv("APEX_DATA_TIMEOUT_SECONDS", "15")),
        signal_publish_confidence_threshold=int(os.getenv("SIGNAL_PUBLISH_CONFIDENCE_THRESHOLD", "80")),
        max_spread_thresholds=spread_thresholds,
    )


settings = _load_settings()
