from __future__ import annotations

import csv
from pathlib import Path
from typing import Optional

from app.services.data_providers.base import (
    MIN_CANDLES_PER_SERIES,
    MarketDataValidationError,
    validate_candle_data,
    validate_limit,
    validate_pair,
    validate_timeframe,
)


class CsvMarketDataProvider:
    def __init__(self, csv_path: Optional[str]) -> None:
        self.csv_path = csv_path
        self.message = "Using CSV/file-backed market data."

    def get_candles(self, pair: str, timeframe: str, limit: int = MIN_CANDLES_PER_SERIES) -> list[dict[str, str | float]]:
        normalized_pair = pair.upper()
        validate_pair(normalized_pair)
        validate_timeframe(timeframe)
        validate_limit(limit)

        rows = self._read_rows()
        candles = [
            self._candle(row)
            for row in rows
            if row.get("pair", "").replace("/", "").replace("_", "").upper() == normalized_pair
            and row.get("timeframe") == timeframe
        ]
        validation = validate_candle_data(candles, minimum=min(50, limit))
        if not validation["valid"]:
            raise MarketDataValidationError(f"CSV market data is invalid: {validation['message']}")
        return candles[-limit:]

    def get_latest_price(self, pair: str, timeframe: str = "1h") -> float:
        return float(self.get_candles(pair=pair, timeframe=timeframe, limit=1)[-1]["close"])

    def _read_rows(self) -> list[dict[str, str]]:
        if not self.csv_path:
            raise MarketDataValidationError("MARKET_DATA_CSV_PATH must be configured when MARKET_DATA_MODE=csv.")
        path = Path(self.csv_path)
        if not path.exists():
            raise MarketDataValidationError(f"CSV market data file was not found: {path}.")
        try:
            with path.open(newline="") as handle:
                reader = csv.DictReader(handle)
                required = {"timestamp", "pair", "timeframe", "open", "high", "low", "close"}
                missing = required - set(reader.fieldnames or [])
                if missing:
                    raise MarketDataValidationError(f"CSV market data is missing columns: {', '.join(sorted(missing))}.")
                return list(reader)
        except OSError as exc:
            raise MarketDataValidationError(f"CSV market data file could not be read: {exc}.") from exc

    def _candle(self, row: dict[str, str]) -> dict[str, str | float]:
        try:
            return {
                "timestamp": row["timestamp"],
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
            }
        except (KeyError, TypeError, ValueError) as exc:
            raise MarketDataValidationError(f"CSV market data contains invalid candle values: {exc}.") from exc
