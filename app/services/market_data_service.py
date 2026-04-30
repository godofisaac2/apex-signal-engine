from __future__ import annotations

from typing import Any

from app.core.config import settings
from app.services.data_providers import (
    DEFAULT_CANDLE_LIMIT,
    MIN_CANDLES_PER_SERIES,
    SUPPORTED_PAIRS,
    SUPPORTED_TIMEFRAMES,
    CsvMarketDataProvider,
    LiveMarketDataProviderStub,
    MarketDataValidationError,
    MockMarketDataProvider,
    validate_candle_data,
)


ACCEPTED_MARKET_DATA_MODES = {"mock", "csv", "live_stub"}


def get_supported_pairs() -> list[str]:
    return list(SUPPORTED_PAIRS)


def get_supported_timeframes() -> list[str]:
    return list(SUPPORTED_TIMEFRAMES)


def get_candles(pair: str, timeframe: str, limit: int = DEFAULT_CANDLE_LIMIT) -> list[dict[str, str | float]]:
    provider = get_market_data_provider()
    return provider.get_candles(pair=pair, timeframe=timeframe, limit=limit)


def get_latest_price(pair: str, timeframe: str = "1h") -> float:
    provider = get_market_data_provider()
    return provider.get_latest_price(pair=pair, timeframe=timeframe)


def get_market_data_provider() -> MockMarketDataProvider | CsvMarketDataProvider | LiveMarketDataProviderStub:
    mode = _normalized_mode()
    if mode == "csv":
        return CsvMarketDataProvider(settings.market_data_csv_path)
    if mode == "live_stub":
        return LiveMarketDataProviderStub(settings.live_data_provider_name)
    return MockMarketDataProvider()


def get_market_data_status() -> dict[str, Any]:
    configured_mode = str(settings.market_data_mode or "mock").lower()
    mode = _normalized_mode()
    provider = get_market_data_provider()
    validation = _provider_validation_status(provider)
    invalid_mode = configured_mode not in ACCEPTED_MARKET_DATA_MODES

    message = getattr(provider, "message", "")
    if invalid_mode:
        message = f"Unsupported MARKET_DATA_MODE '{configured_mode}'. Falling back to deterministic mock market data."

    return {
        "mode": mode,
        "configured_mode": configured_mode,
        "provider": provider.__class__.__name__,
        "supported_pairs": get_supported_pairs(),
        "supported_timeframes": get_supported_timeframes(),
        "live_ready": False,
        "message": message,
        "validation": validation,
    }


def _normalized_mode() -> str:
    mode = str(settings.market_data_mode or "mock").lower()
    if mode not in ACCEPTED_MARKET_DATA_MODES:
        return "mock"
    return mode


def _provider_validation_status(provider: MockMarketDataProvider | CsvMarketDataProvider | LiveMarketDataProviderStub) -> dict[str, Any]:
    if isinstance(provider, LiveMarketDataProviderStub):
        return {"valid": False, "message": provider.message, "candle_count": 0}
    try:
        candles = provider.get_candles(pair=SUPPORTED_PAIRS[0], timeframe="1h", limit=50)
        return validate_candle_data(candles, minimum=50)
    except MarketDataValidationError as exc:
        return {"valid": False, "message": str(exc), "candle_count": 0}
