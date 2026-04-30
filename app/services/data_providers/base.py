from __future__ import annotations

from typing import Protocol


SUPPORTED_PAIRS = ("EURUSD", "GBPUSD", "USDJPY", "USDCHF", "XAUUSD", "GBPJPY")
SUPPORTED_TIMEFRAMES = ("5m", "15m", "1h", "4h", "1d")
DEFAULT_CANDLE_LIMIT = 100
MIN_CANDLES_PER_SERIES = 250
MIN_VALIDATION_CANDLES = 50


class MarketDataValidationError(ValueError):
    pass


class MarketDataProvider(Protocol):
    def get_candles(self, pair: str, timeframe: str, limit: int = MIN_CANDLES_PER_SERIES) -> list[dict[str, str | float]]:
        ...

    def get_latest_price(self, pair: str, timeframe: str = "1h") -> float:
        ...


def normalize_pair(pair: str) -> str:
    return pair.replace("/", "").replace("_", "").upper()


def validate_pair(pair: str) -> None:
    if pair not in SUPPORTED_PAIRS:
        supported = ", ".join(SUPPORTED_PAIRS)
        raise MarketDataValidationError(f"Unsupported pair '{pair}'. Supported pairs: {supported}.")


def validate_timeframe(timeframe: str) -> None:
    if timeframe not in SUPPORTED_TIMEFRAMES:
        supported = ", ".join(SUPPORTED_TIMEFRAMES)
        raise MarketDataValidationError(
            f"Unsupported timeframe '{timeframe}'. Supported timeframes: {supported}."
        )


def validate_limit(limit: int) -> None:
    if limit < 1 or limit > MIN_CANDLES_PER_SERIES:
        raise MarketDataValidationError(
            f"Invalid limit '{limit}'. Limit must be between 1 and {MIN_CANDLES_PER_SERIES}."
        )


def validate_candle_data(candles: list[dict[str, str | float]], minimum: int = MIN_VALIDATION_CANDLES) -> dict[str, str | bool | int]:
    required_columns = {"timestamp", "open", "high", "low", "close"}
    if len(candles) < minimum:
        return {"valid": False, "message": f"Expected at least {minimum} candles, received {len(candles)}.", "candle_count": len(candles)}

    for index, candle in enumerate(candles):
        missing = required_columns - set(candle)
        if missing:
            return {"valid": False, "message": f"Candle {index} is missing required columns: {', '.join(sorted(missing))}.", "candle_count": len(candles)}
        try:
            open_price = float(candle["open"])
            high = float(candle["high"])
            low = float(candle["low"])
            close = float(candle["close"])
        except (TypeError, ValueError):
            return {"valid": False, "message": f"Candle {index} has non-numeric open/high/low/close data.", "candle_count": len(candles)}
        if any(value is None for value in (open_price, high, low, close)):
            return {"valid": False, "message": f"Candle {index} has missing open/high/low/close data.", "candle_count": len(candles)}
        if high < low:
            return {"valid": False, "message": f"Candle {index} has high below low.", "candle_count": len(candles)}

    return {"valid": True, "message": "Candle data validation passed.", "candle_count": len(candles)}
