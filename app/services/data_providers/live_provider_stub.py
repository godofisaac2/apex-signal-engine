from __future__ import annotations

from app.services.data_providers.base import MIN_CANDLES_PER_SERIES, MarketDataValidationError


class LiveMarketDataProviderStub:
    message = "Live market data provider is not configured yet."

    def __init__(self, provider_name: str = "unconfigured") -> None:
        self.provider_name = provider_name

    def get_candles(self, pair: str, timeframe: str, limit: int = MIN_CANDLES_PER_SERIES) -> list[dict[str, str | float]]:
        raise MarketDataValidationError(self.message)

    def get_latest_price(self, pair: str, timeframe: str = "1h") -> float:
        raise MarketDataValidationError(self.message)
