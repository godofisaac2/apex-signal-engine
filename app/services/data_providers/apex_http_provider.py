from __future__ import annotations

from typing import Any, Optional

import requests

from app.services.data_providers.base import (
    MIN_CANDLES_PER_SERIES,
    MarketDataValidationError,
    normalize_pair,
    validate_candle_data,
    validate_limit,
    validate_timeframe,
)


APEX_HTTP_MESSAGE = "Using Apex platform market data endpoints."
APEX_HTTP_UNAVAILABLE = "Apex platform market data endpoints are unavailable."


class ApexCandleUnavailableError(MarketDataValidationError):
    def __init__(
        self,
        pair: str,
        timeframe: str,
        message: str,
        hint: str | None = None,
    ) -> None:
        super().__init__(message)
        self.pair = pair
        self.timeframe = timeframe
        self.message = message
        self.hint = hint


class ApexHttpMarketDataProvider:
    ENGINE_TO_APEX = {
        "EURUSD": "EUR_USD",
        "GBPUSD": "GBP_USD",
        "USDJPY": "USD_JPY",
        "USDCHF": "USD_CHF",
        "XAUUSD": "XAU_USD",
        "GBPJPY": "GBP_JPY",
    }
    APEX_TO_ENGINE = {value: key for key, value in ENGINE_TO_APEX.items()}

    def __init__(self, base_url: str = "http://127.0.0.1:8000", timeout_seconds: float = 5.0) -> None:
        self.base_url = (base_url or "http://127.0.0.1:8000").rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.message = APEX_HTTP_MESSAGE
        self.last_error: Optional[str] = None
        self.latest_metadata: dict[str, Any] = {}

    def get_supported_pairs(self) -> list[str]:
        payload = self._get_json("/api/market-data/pairs")
        pairs = payload.get("pairs") if isinstance(payload, dict) else None
        if not isinstance(pairs, list):
            raise MarketDataValidationError("Apex pairs response did not include a pairs list.")

        supported = []
        for item in pairs:
            if not isinstance(item, dict):
                continue
            engine_symbol = normalize_pair(str(item.get("engine_symbol") or ""))
            apex_symbol = str(item.get("apex_symbol") or "").upper()
            if not engine_symbol and apex_symbol:
                engine_symbol = self.APEX_TO_ENGINE.get(apex_symbol, normalize_pair(apex_symbol))
            if engine_symbol:
                supported.append(engine_symbol)
                if apex_symbol:
                    self.ENGINE_TO_APEX[engine_symbol] = apex_symbol
                    self.APEX_TO_ENGINE[apex_symbol] = engine_symbol

        if not supported:
            raise MarketDataValidationError("Apex pairs response did not include supported engine symbols.")
        return supported

    def get_candles(self, pair: str, timeframe: str = "1h", limit: int = MIN_CANDLES_PER_SERIES) -> list[dict[str, str | float]]:
        normalized_pair = normalize_pair(pair)
        validate_timeframe(timeframe)
        validate_limit(limit)
        self._validate_apex_supported_pair(normalized_pair)

        payload = self._get_json(
            f"/api/market-data/candles/{normalized_pair}",
            params={"timeframe": timeframe, "limit": limit},
        )
        if isinstance(payload, dict) and payload.get("available") is False:
            error = str(payload.get("error") or "Candle data unavailable from Apex provider.")
            hint = payload.get("hint")
            self.last_error = error
            raise ApexCandleUnavailableError(
                pair=normalized_pair,
                timeframe=timeframe,
                message=error,
                hint=str(hint) if hint else None,
            )
        raw_candles = payload.get("candles") if isinstance(payload, dict) else None
        candles = normalize_apex_candles(raw_candles)
        validation = validate_candle_data(candles, minimum=min(50, limit))
        if not validation["valid"]:
            self.last_error = f"Apex candle validation failed: {validation['message']}"
            raise ApexCandleUnavailableError(
                pair=normalized_pair,
                timeframe=timeframe,
                message=self.last_error,
            )
        return candles[-limit:]

    def get_latest_price(self, pair: str, timeframe: str = "1h") -> float:
        normalized_pair = normalize_pair(pair)
        validate_timeframe(timeframe)
        self._validate_apex_supported_pair(normalized_pair)

        payload = self._get_json(f"/api/market-data/latest/{normalized_pair}")
        if not isinstance(payload, dict):
            raise MarketDataValidationError("Apex latest price response was not an object.")

        self.latest_metadata[normalized_pair] = {
            key: payload.get(key)
            for key in ("bid", "ask", "spread", "spread_pips", "broker_tick", "tradable", "source", "digits", "point")
        }
        mid = payload.get("mid")
        if mid is None:
            raise MarketDataValidationError(f"Apex latest price response did not include mid for {normalized_pair}.")
        try:
            return float(mid)
        except (TypeError, ValueError) as exc:
            raise MarketDataValidationError(f"Apex latest price mid was not numeric for {normalized_pair}.") from exc

    def _validate_apex_supported_pair(self, pair: str) -> None:
        supported = self.get_supported_pairs()
        if pair not in supported:
            raise MarketDataValidationError(
                f"Unsupported pair '{pair}' for Apex data provider. Supported pairs: {', '.join(supported)}."
            )

    def _get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = f"{self.base_url}{path}"
        try:
            response = requests.get(url, params=params, timeout=self.timeout_seconds)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            self.last_error = f"{APEX_HTTP_UNAVAILABLE} {exc}"
            raise MarketDataValidationError(self.last_error) from exc
        except ValueError as exc:
            self.last_error = "Apex market data response was not valid JSON."
            raise MarketDataValidationError(self.last_error) from exc


def normalize_apex_candles(raw_candles: Any) -> list[dict[str, str | float]]:
    if not isinstance(raw_candles, list):
        raise MarketDataValidationError("Apex candles response did not include a candles list.")

    candles = []
    for candle in raw_candles:
        if not isinstance(candle, dict):
            continue
        try:
            candles.append(
                {
                    "timestamp": str(candle["timestamp"]),
                    "open": float(candle["open"]),
                    "high": float(candle["high"]),
                    "low": float(candle["low"]),
                    "close": float(candle["close"]),
                }
            )
        except (KeyError, TypeError, ValueError):
            continue
    return candles
