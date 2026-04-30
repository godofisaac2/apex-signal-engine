from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


SMA_PERIOD = 20
EMA_PERIOD = 20
RSI_PERIOD = 14
ATR_PERIOD = 14
STOCHASTIC_PERIOD = 14
STOCHASTIC_SIGNAL_PERIOD = 3
ADX_PERIOD = 14
MACD_FAST_PERIOD = 12
MACD_SLOW_PERIOD = 26
MACD_SIGNAL_PERIOD = 9


def calculate_indicators(candles_df: pd.DataFrame, include_dataframe: bool = False) -> dict[str, Any]:
    df = _prepare_candles_dataframe(candles_df)

    df["sma"] = calculate_sma(df["close"], SMA_PERIOD)
    df["ema"] = calculate_ema(df["close"], EMA_PERIOD)
    df["rsi"] = calculate_rsi(df["close"], RSI_PERIOD)

    macd = calculate_macd(df["close"])
    df["macd"] = macd["macd"]
    df["macd_signal"] = macd["macd_signal"]
    df["macd_histogram"] = macd["macd_histogram"]

    df["atr"] = calculate_atr(df, ATR_PERIOD)

    stochastic = calculate_stochastic(df)
    df["stochastic_k"] = stochastic["stochastic_k"]
    df["stochastic_d"] = stochastic["stochastic_d"]

    df["adx"] = calculate_adx(df, ADX_PERIOD)

    latest = df.iloc[-1]
    result = {
        "calculated_timestamp": latest["timestamp"],
        "latest_close": _to_float(latest["close"]),
        "sma": _to_float(latest["sma"]),
        "ema": _to_float(latest["ema"]),
        "rsi": _to_float(latest["rsi"]),
        "macd": {
            "value": _to_float(latest["macd"]),
            "signal": _to_float(latest["macd_signal"]),
            "histogram": _to_float(latest["macd_histogram"]),
        },
        "atr": _to_float(latest["atr"]),
        "stochastic": {
            "k": _to_float(latest["stochastic_k"]),
            "d": _to_float(latest["stochastic_d"]),
        },
        "adx": _to_float(latest["adx"]),
    }

    if include_dataframe:
        result["dataframe"] = df

    return result


def calculate_sma(close: pd.Series, period: int = SMA_PERIOD) -> pd.Series:
    return close.rolling(window=period, min_periods=period).mean()


def calculate_ema(close: pd.Series, period: int = EMA_PERIOD) -> pd.Series:
    return close.ewm(span=period, adjust=False).mean()


def calculate_rsi(close: pd.Series, period: int = RSI_PERIOD) -> pd.Series:
    delta = close.diff()
    gains = delta.clip(lower=0)
    losses = -delta.clip(upper=0)

    average_gain = gains.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    average_loss = losses.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()

    relative_strength = average_gain / average_loss
    rsi = 100 - (100 / (1 + relative_strength))
    return rsi.replace([np.inf, -np.inf], 100).fillna(50)


def calculate_macd(
    close: pd.Series,
    fast_period: int = MACD_FAST_PERIOD,
    slow_period: int = MACD_SLOW_PERIOD,
    signal_period: int = MACD_SIGNAL_PERIOD,
) -> dict[str, pd.Series]:
    fast_ema = calculate_ema(close, fast_period)
    slow_ema = calculate_ema(close, slow_period)
    macd = fast_ema - slow_ema
    macd_signal = calculate_ema(macd, signal_period)
    macd_histogram = macd - macd_signal

    return {
        "macd": macd,
        "macd_signal": macd_signal,
        "macd_histogram": macd_histogram,
    }


def calculate_atr(candles_df: pd.DataFrame, period: int = ATR_PERIOD) -> pd.Series:
    true_range = _calculate_true_range(candles_df)
    return true_range.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()


def calculate_stochastic(
    candles_df: pd.DataFrame,
    period: int = STOCHASTIC_PERIOD,
    signal_period: int = STOCHASTIC_SIGNAL_PERIOD,
) -> dict[str, pd.Series]:
    lowest_low = candles_df["low"].rolling(window=period, min_periods=period).min()
    highest_high = candles_df["high"].rolling(window=period, min_periods=period).max()
    price_range = highest_high - lowest_low

    stochastic_k = ((candles_df["close"] - lowest_low) / price_range.replace(0, np.nan)) * 100
    stochastic_d = stochastic_k.rolling(window=signal_period, min_periods=signal_period).mean()

    return {
        "stochastic_k": stochastic_k.fillna(50),
        "stochastic_d": stochastic_d.fillna(50),
    }


def calculate_adx(candles_df: pd.DataFrame, period: int = ADX_PERIOD) -> pd.Series:
    high = candles_df["high"]
    low = candles_df["low"]
    true_range = _calculate_true_range(candles_df)

    high_move = high.diff()
    low_move = -low.diff()

    plus_dm = pd.Series(
        np.where((high_move > low_move) & (high_move > 0), high_move, 0.0),
        index=candles_df.index,
    )
    minus_dm = pd.Series(
        np.where((low_move > high_move) & (low_move > 0), low_move, 0.0),
        index=candles_df.index,
    )

    atr = true_range.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    plus_di = 100 * plus_dm.ewm(alpha=1 / period, min_periods=period, adjust=False).mean() / atr
    minus_di = 100 * minus_dm.ewm(alpha=1 / period, min_periods=period, adjust=False).mean() / atr

    directional_sum = plus_di + minus_di
    dx = (abs(plus_di - minus_di) / directional_sum.replace(0, np.nan)) * 100
    return dx.ewm(alpha=1 / period, min_periods=period, adjust=False).mean().fillna(0)


def _prepare_candles_dataframe(candles_df: pd.DataFrame) -> pd.DataFrame:
    required_columns = {"timestamp", "open", "high", "low", "close"}
    missing_columns = required_columns - set(candles_df.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise ValueError(f"Candles dataframe is missing required columns: {missing}.")

    df = candles_df.copy()
    df["timestamp"] = df["timestamp"].astype(str)
    for column in ("open", "high", "low", "close"):
        df[column] = pd.to_numeric(df[column], errors="raise")

    return df


def _calculate_true_range(candles_df: pd.DataFrame) -> pd.Series:
    previous_close = candles_df["close"].shift(1)
    ranges = pd.concat(
        [
            candles_df["high"] - candles_df["low"],
            (candles_df["high"] - previous_close).abs(),
            (candles_df["low"] - previous_close).abs(),
        ],
        axis=1,
    )
    return ranges.max(axis=1)


def _to_float(value: Any) -> float | None:
    if pd.isna(value):
        return None
    return round(float(value), 6)
