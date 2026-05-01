from __future__ import annotations

from fastapi.testclient import TestClient

import app.services.data_providers.live_http_provider as live_http_provider
from app.core.config import settings
from app.main import app
from app.services.data_providers import LIVE_PROVIDER_NOT_CONFIGURED, LiveHttpMarketDataProvider
from app.services.market_data_service import SUPPORTED_PAIRS, SUPPORTED_TIMEFRAMES, get_candles, get_market_data_status


client = TestClient(app)


class FakeLiveResponse:
    def __init__(self, payload) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self._payload


def _live_candles(count: int = 50) -> list[dict[str, float | str]]:
    candles = []
    for index in range(count):
        close = 1.1 + (index * 0.0001)
        candles.append(
            {
                "timestamp": f"2026-01-01T{index % 24:02d}:00:00Z",
                "open": close - 0.0002,
                "high": close + 0.0005,
                "low": close - 0.0005,
                "close": close,
            }
        )
    return candles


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


def test_live_mode_missing_config_returns_controlled_error_and_status(monkeypatch) -> None:
    monkeypatch.setattr(settings, "market_data_mode", "live")
    monkeypatch.setattr(settings, "live_data_base_url", None)
    monkeypatch.setattr(settings, "live_data_api_key", None)
    monkeypatch.setattr(settings, "live_data_provider_name", "generic")

    response = client.get("/api/v1/candles/EURUSD?timeframe=1h&limit=50")
    status = get_market_data_status()

    assert response.status_code == 400
    assert LIVE_PROVIDER_NOT_CONFIGURED in response.json()["detail"]
    assert status["mode"] == "live"
    assert status["provider"] == "LiveHttpMarketDataProvider"
    assert status["live_ready"] is False
    assert status["configured"] is False
    assert status["base_url_present"] is False
    assert status["api_key_present"] is False
    assert status["message"] == LIVE_PROVIDER_NOT_CONFIGURED


def test_live_provider_normalizes_supported_response_shape_a(monkeypatch) -> None:
    def fake_get(url, params, headers, timeout):
        assert url == "https://example.test/candles"
        assert params == {"pair": "EURUSD", "timeframe": "1h", "limit": 50}
        assert headers["Authorization"] == "Bearer test-token"
        assert timeout == 10
        return FakeLiveResponse({"candles": _live_candles(50)})

    monkeypatch.setattr(live_http_provider.requests, "get", fake_get)
    provider = LiveHttpMarketDataProvider(
        provider_name="test",
        base_url="https://example.test",
        api_key="test-token",
        auth_mode="bearer",
    )

    candles = provider.get_candles("EURUSD", "1h", 50)

    assert len(candles) == 50
    assert candles[0]["timestamp"].startswith("2026-01-01T")
    assert isinstance(candles[0]["close"], float)


def test_live_provider_normalizes_supported_response_shape_b(monkeypatch) -> None:
    def fake_get(url, params, headers, timeout):
        assert "api_key" in params
        assert params["api_key"] == "test-token"
        assert "Authorization" not in headers
        return FakeLiveResponse(_live_candles(60))

    monkeypatch.setattr(live_http_provider.requests, "get", fake_get)
    provider = LiveHttpMarketDataProvider(
        provider_name="test",
        base_url="https://example.test",
        api_key="test-token",
        auth_mode="query_param",
    )

    candles = provider.get_candles("GBPUSD", "1h", 50)

    assert len(candles) == 50
    assert candles[-1]["close"] == _live_candles(60)[-1]["close"]


def test_market_data_status_reflects_live_mode_config(monkeypatch) -> None:
    monkeypatch.setattr(settings, "market_data_mode", "live")
    monkeypatch.setattr(settings, "live_data_base_url", "https://example.test")
    monkeypatch.setattr(settings, "live_data_api_key", "test-token")
    monkeypatch.setattr(settings, "live_data_provider_name", "generic-http")
    monkeypatch.setattr(settings, "live_data_auth_mode", "bearer")

    status = get_market_data_status()

    assert status["mode"] == "live"
    assert status["provider"] == "LiveHttpMarketDataProvider"
    assert status["live_ready"] is True
    assert status["configured"] is True
    assert status["base_url_present"] is True
    assert status["api_key_present"] is True
    assert status["validation"]["message"] == "Live provider configured; candle validation runs on fetch."
