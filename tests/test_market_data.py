from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services.market_data_service import SUPPORTED_PAIRS, SUPPORTED_TIMEFRAMES, get_candles, get_market_data_status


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


def test_default_mock_provider_works(monkeypatch) -> None:
    monkeypatch.setattr(settings, "market_data_mode", "mock")

    candles = get_candles("EURUSD", "1h", 50)
    status = get_market_data_status()

    assert len(candles) == 50
    assert status["mode"] == "mock"
    assert status["provider"] == "MockMarketDataProvider"
    assert status["validation"]["valid"] is True


def test_market_data_status_endpoint_returns_mode_and_provider(monkeypatch) -> None:
    monkeypatch.setattr(settings, "market_data_mode", "mock")

    response = client.get("/api/v1/market-data/status")
    payload = response.json()

    assert response.status_code == 200
    assert payload["mode"] == "mock"
    assert payload["provider"] == "MockMarketDataProvider"
    assert payload["supported_pairs"] == list(SUPPORTED_PAIRS)
    assert payload["supported_timeframes"] == list(SUPPORTED_TIMEFRAMES)
    assert payload["live_ready"] is False
    assert payload["message"] == "Using deterministic mock market data."


def test_unsupported_market_data_mode_falls_back_safely(monkeypatch) -> None:
    monkeypatch.setattr(settings, "market_data_mode", "unknown")

    status = get_market_data_status()
    candles = get_candles("EURUSD", "1h", 50)

    assert status["mode"] == "mock"
    assert status["configured_mode"] == "unknown"
    assert status["provider"] == "MockMarketDataProvider"
    assert "Unsupported MARKET_DATA_MODE 'unknown'" in status["message"]
    assert len(candles) == 50


def test_csv_provider_rejects_missing_file_clearly(monkeypatch) -> None:
    monkeypatch.setattr(settings, "market_data_mode", "csv")
    monkeypatch.setattr(settings, "market_data_csv_path", "/private/tmp/missing-apex-market-data.csv")

    response = client.get("/api/v1/candles/EURUSD?timeframe=1h&limit=50")
    status = get_market_data_status()

    assert response.status_code == 400
    assert "CSV market data file was not found" in response.json()["detail"]
    assert status["mode"] == "csv"
    assert status["provider"] == "CsvMarketDataProvider"
    assert status["validation"]["valid"] is False
