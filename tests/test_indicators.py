import pandas as pd
from fastapi.testclient import TestClient

from app.main import app
from app.services.indicator_service import calculate_indicators


client = TestClient(app)


def _sample_candles() -> pd.DataFrame:
    rows = []
    for index in range(60):
        close = 100 + index
        rows.append(
            {
                "timestamp": f"2026-01-01T{index % 24:02d}:00:00+00:00",
                "open": close - 0.5,
                "high": close + 1.0,
                "low": close - 1.0,
                "close": close,
            }
        )
    return pd.DataFrame(rows)


def test_calculate_indicators_returns_latest_values_for_deterministic_data() -> None:
    result = calculate_indicators(_sample_candles())

    assert result["calculated_timestamp"] == "2026-01-01T11:00:00+00:00"
    assert result["latest_close"] == 159.0
    assert result["sma"] == 149.5
    assert result["ema"] > result["sma"]
    assert result["rsi"] == 100.0
    assert result["macd"]["value"] > 0
    assert result["macd"]["histogram"] >= 0
    assert result["atr"] > 0
    assert result["stochastic"]["k"] > 90
    assert result["adx"] > 0


def test_calculate_indicators_can_return_full_dataframe() -> None:
    result = calculate_indicators(_sample_candles(), include_dataframe=True)
    dataframe = result["dataframe"]

    assert isinstance(dataframe, pd.DataFrame)
    assert "sma" in dataframe.columns
    assert "ema" in dataframe.columns
    assert "rsi" in dataframe.columns
    assert "macd" in dataframe.columns
    assert "atr" in dataframe.columns
    assert "stochastic_k" in dataframe.columns
    assert "adx" in dataframe.columns


def test_indicator_endpoint_returns_latest_indicator_snapshot() -> None:
    response = client.get("/api/v1/indicators/EURUSD?timeframe=1h")
    payload = response.json()

    assert response.status_code == 200
    assert payload["pair"] == "EURUSD"
    assert payload["timeframe"] == "1h"
    assert payload["latest_close"] is not None
    assert payload["sma"] is not None
    assert payload["ema"] is not None
    assert payload["rsi"] is not None
    assert "value" in payload["macd"]
    assert payload["atr"] is not None
    assert payload["calculated_timestamp"]


def test_indicator_endpoint_reuses_market_data_validation() -> None:
    response = client.get("/api/v1/indicators/AUDUSD?timeframe=1h")

    assert response.status_code == 400
    assert "Unsupported pair 'AUDUSD'" in response.json()["detail"]
