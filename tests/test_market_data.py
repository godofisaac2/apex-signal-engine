from fastapi.testclient import TestClient

from app.main import app
from app.services.market_data_service import SUPPORTED_PAIRS, SUPPORTED_TIMEFRAMES


client = TestClient(app)


def test_supported_pairs_endpoint() -> None:
    response = client.get("/api/v1/pairs")

    assert response.status_code == 200
    assert response.json()["pairs"] == list(SUPPORTED_PAIRS)


def test_candles_endpoint_returns_expected_structure() -> None:
    response = client.get("/api/v1/candles/EURUSD?timeframe=1h&limit=100")
    payload = response.json()

    assert response.status_code == 200
    assert payload["pair"] == "EURUSD"
    assert payload["timeframe"] == "1h"
    assert payload["limit"] == 100
    assert len(payload["candles"]) == 100

    candle = payload["candles"][0]
    assert set(candle.keys()) == {"timestamp", "open", "high", "low", "close"}
    assert isinstance(candle["timestamp"], str)
    assert isinstance(candle["open"], float)
    assert isinstance(candle["high"], float)
    assert isinstance(candle["low"], float)
    assert isinstance(candle["close"], float)


def test_all_supported_pairs_and_timeframes_have_250_candles_available() -> None:
    for pair in SUPPORTED_PAIRS:
        for timeframe in SUPPORTED_TIMEFRAMES:
            response = client.get(f"/api/v1/candles/{pair}?timeframe={timeframe}&limit=250")

            assert response.status_code == 200
            assert len(response.json()["candles"]) == 250


def test_unsupported_pair_returns_clear_error() -> None:
    response = client.get("/api/v1/candles/AUDUSD?timeframe=1h")

    assert response.status_code == 400
    assert "Unsupported pair 'AUDUSD'" in response.json()["detail"]


def test_unsupported_timeframe_returns_clear_error() -> None:
    response = client.get("/api/v1/candles/EURUSD?timeframe=30m")

    assert response.status_code == 400
    assert "Unsupported timeframe '30m'" in response.json()["detail"]
