from __future__ import annotations

from typing import Any, Optional

import requests

from app.services.data_providers.base import (
    MIN_CANDLES_PER_SERIES,
    MarketDataValidationError,
    validate_candle_data,
    validate_limit,
    validate_pair,
    validate_timeframe,
)


LIVE_PROVIDER_NOT_CONFIGURED = "Live data provider is not configured. Set LIVE_DATA_BASE_URL and LIVE_DATA_API_KEY."


class LiveHttpMarketDataProvider:
    provider_timeframe_map = {
        "5m": "5m",
        "15m": "15m",
        "1h": "1h",
        "4h": "4h",
        "1d": "1d",
    }

    def __init__(
        self,
        provider_name: str = "unconfigured",
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        auth_mode: str = "bearer",
        timeout_seconds: int = 10,
    ) -> None:
        self.provider_name = provider_name
        self.base_url = base_url.rstrip("/") if base_url else None
        self.api_key = api_key
        self.auth_mode = (auth_mode or "bearer").lower()
        self.timeout_seconds = timeout_seconds
        self.message = "Using generic HTTP live market data provider."
        self.last_error: Optional[str] = None

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.api_key)

    def get_candles(self, pair: str, timeframe: str, limit: int = MIN_CANDLES_PER_SERIES) -> list[dict[str, str | float]]:
        normalized_pair = pair.upper()
        validate_pair(normalized_pair)
        validate_timeframe(timeframe)
        validate_limit(limit)
        self._ensure_configured()

        provider_timeframe = self.provider_timeframe_map.get(timeframe, timeframe)
        response_payload = self._request_candles(normalized_pair, provider_timeframe, limit)
        candles = adapt_live_candle_response(response_payload)
        validation = validate_candle_data(candles, minimum=min(50, limit))
        if not validation["valid"]:
            self.last_error = f"Live market data validation failed: {validation['message']}"
            raise MarketDataValidationError(self.last_error)
        return candles[-limit:]

    def get_latest_price(self, pair: str, timeframe: str = "1h") -> float:
        return float(self.get_candles(pair=pair, timeframe=timeframe, limit=1)[-1]["close"])

    def _ensure_configured(self) -> None:
        if not self.configured:
            self.last_error = LIVE_PROVIDER_NOT_CONFIGURED
            raise MarketDataValidationError(LIVE_PROVIDER_NOT_CONFIGURED)

    def _request_candles(self, pair: str, timeframe: str, limit: int) -> Any:
        assert self.base_url is not None
        headers = {"Accept": "application/json"}
        params: dict[str, Any] = {"pair": pair, "timeframe": timeframe, "limit": limit}
        if self.auth_mode == "query_param":
            params["api_key"] = self.api_key
        else:
            headers["Authorization"] = f"Bearer {self.api_key}"

        try:
            response = requests.get(
                f"{self.base_url}/candles",
                params=params,
                headers=headers,
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            self.last_error = f"Live market data request failed: {exc}"
            raise MarketDataValidationError(self.last_error) from exc
        except ValueError as exc:
            self.last_error = "Live market data response was not valid JSON."
            raise MarketDataValidationError(self.last_error) from exc


def adapt_live_candle_response(payload: Any) -> list[dict[str, str | float]]:
    if isinstance(payload, dict):
        candles = payload.get("candles")
    else:
        candles = payload

    if not isinstance(candles, list):
        raise MarketDataValidationError("Live market data response must contain a candles list.")

    normalized = []
    for candle in candles:
        if not isinstance(candle, dict):
            raise MarketDataValidationError("Live market data response contains a non-object candle.")
        try:
            normalized.append(
                {
                    "timestamp": str(candle["timestamp"]),
                    "open": float(candle["open"]),
                    "high": float(candle["high"]),
                    "low": float(candle["low"]),
                    "close": float(candle["close"]),
                }
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise MarketDataValidationError(f"Live market data response contains invalid candle values: {exc}.") from exc
    return normalized
