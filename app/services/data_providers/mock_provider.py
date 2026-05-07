from __future__ import annotations

from datetime import datetime, timedelta, timezone
from math import cos, sin

from app.services.data_providers.base import MIN_CANDLES_PER_SERIES, validate_limit, validate_pair, validate_timeframe


_TIMEFRAME_DELTAS = {
    "5m": timedelta(minutes=5),
    "15m": timedelta(minutes=15),
    "1h": timedelta(hours=1),
    "4h": timedelta(hours=4),
    "1d": timedelta(days=1),
}

_BASE_PRICES = {
    "EURUSD": 1.0850,
    "GBPUSD": 1.2650,
    "USDJPY": 155.20,
    "USDCHF": 0.9100,
    "XAUUSD": 2325.00,
    "GBPJPY": 196.30,
}

_PAIR_REGIMES = {
    "EURUSD": {"trend": -0.000130, "volatility": 0.00055, "cycle": 0.00012},
    "GBPUSD": {"trend": 0.000040, "volatility": 0.00050, "cycle": 0.00016},
    "USDJPY": {"trend": 0.000115, "volatility": 0.00062, "cycle": 0.00015},
    "USDCHF": {"trend": 0.000000, "volatility": 0.00012, "cycle": 0.000045},
    "XAUUSD": {"trend": -0.000180, "volatility": 0.00135, "cycle": 0.00025},
    "GBPJPY": {"trend": 0.000100, "volatility": 0.00105, "cycle": 0.00035},
}

_TIMEFRAME_BEHAVIOR = {
    "5m": {"trend_scale": 0.55, "volatility_scale": 0.70},
    "15m": {"trend_scale": 0.75, "volatility_scale": 0.85},
    "1h": {"trend_scale": 1.00, "volatility_scale": 1.00},
    "4h": {"trend_scale": 1.35, "volatility_scale": 1.20},
    "1d": {"trend_scale": 1.75, "volatility_scale": 1.45},
}


class MockMarketDataProvider:
    message = "Using deterministic mock market data."

    def get_candles(self, pair: str, timeframe: str, limit: int = MIN_CANDLES_PER_SERIES) -> list[dict[str, str | float]]:
        normalized_pair = pair.upper()
        validate_pair(normalized_pair)
        validate_timeframe(timeframe)
        validate_limit(limit)

        candles = self._generate_candles(normalized_pair, timeframe)
        return candles[-limit:]

    def get_latest_price(self, pair: str, timeframe: str = "1h") -> float:
        return float(self.get_candles(pair=pair, timeframe=timeframe, limit=1)[-1]["close"])

    def _generate_candles(self, pair: str, timeframe: str) -> list[dict[str, str | float]]:
        delta = _TIMEFRAME_DELTAS[timeframe]
        base_price = _BASE_PRICES[pair]
        regime = _PAIR_REGIMES[pair]
        timeframe_profile = _TIMEFRAME_BEHAVIOR[timeframe]
        precision = 2 if pair == "XAUUSD" else 3 if pair.endswith("JPY") else 5
        latest = _align_to_latest_closed_candle(timeframe)
        start = latest - (delta * (MIN_CANDLES_PER_SERIES - 1))

        candles = []
        previous_close = base_price

        for index in range(MIN_CANDLES_PER_SERIES):
            timestamp = start + (delta * index)
            centered_index = index - (MIN_CANDLES_PER_SERIES / 2)
            trend = centered_index * base_price * regime["trend"] * timeframe_profile["trend_scale"]
            wave = sin(index / 10) * base_price * regime["cycle"]
            pulse = cos(index / 4.5) * base_price * regime["volatility"] * timeframe_profile["volatility_scale"] * 0.35
            micro_swing = sin(index / 2.8 + len(pair)) * base_price * regime["volatility"] * timeframe_profile["volatility_scale"] * 0.18
            candle_open = previous_close
            candle_close = base_price + trend + wave + pulse + micro_swing
            wick = base_price * regime["volatility"] * timeframe_profile["volatility_scale"] * (0.35 + abs(sin(index / 7)) * 0.35)
            candle_high = max(candle_open, candle_close) + wick
            candle_low = min(candle_open, candle_close) - wick

            candle = {
                "timestamp": timestamp.isoformat(),
                "open": round(candle_open, precision),
                "high": round(candle_high, precision),
                "low": round(candle_low, precision),
                "close": round(candle_close, precision),
            }
            candles.append(candle)
            previous_close = candle["close"]

        return candles


def _align_to_latest_closed_candle(timeframe: str) -> datetime:
    now = datetime.now(timezone.utc)
    delta = _TIMEFRAME_DELTAS.get(timeframe, timedelta(hours=1))
    seconds = int(delta.total_seconds())
    epoch = int(now.timestamp())
    return datetime.fromtimestamp(epoch - (epoch % seconds), tz=timezone.utc)
