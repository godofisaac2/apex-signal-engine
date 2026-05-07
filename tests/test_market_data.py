from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

import app.services.data_providers.live_http_provider as live_http_provider
import app.services.data_providers.apex_http_provider as apex_http_provider
from app.core.config import settings
from app.main import app
from app.services.data_providers import LIVE_PROVIDER_NOT_CONFIGURED, ApexCandleUnavailableError, ApexHttpMarketDataProvider, LiveHttpMarketDataProvider
from app.services.market_data_service import SUPPORTED_PAIRS, SUPPORTED_TIMEFRAMES, get_candles, get_market_data_provider, get_market_data_status


client = TestClient(app)


class FakeLiveResponse:
    def __init__(self, payload) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self._payload


class FakeApexResponse:
    def __init__(self, payload) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self._payload


def _live_candles(count: int = 50) -> list[dict[str, float | str]]:
    candles = []
    start = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) - timedelta(hours=count - 1)
    for index in range(count):
        close = 1.1 + (index * 0.0001)
        candles.append(
            {
                "timestamp": (start + timedelta(hours=index)).isoformat(),
                "open": close - 0.0002,
                "high": close + 0.0005,
                "low": close - 0.0005,
                "close": close,
            }
        )
    return candles


def _stale_candles(count: int = 50) -> list[dict[str, float | str]]:
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    candles = []
    for index in range(count):
        close = 1.1 + (index * 0.0001)
        candles.append(
            {
                "timestamp": (start + timedelta(hours=index)).isoformat(),
                "open": close - 0.0002,
                "high": close + 0.0005,
                "low": close - 0.0005,
                "close": close,
            }
        )
    return candles


def _apex_pairs() -> dict:
    return {
        "pairs": [
            {"apex_symbol": "EUR_USD", "engine_symbol": "EURUSD", "display": "EUR/USD", "category": "FX"},
            {"apex_symbol": "XAU_USD", "engine_symbol": "XAUUSD", "display": "XAU/USD", "category": "METAL"},
        ],
        "source": "Apex DataManager",
    }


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
    assert "T" in candles[0]["timestamp"]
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


def test_apex_provider_normalizes_pair_list(monkeypatch) -> None:
    def fake_get(url, params=None, timeout=None):
        assert url == "http://apex.test/api/market-data/pairs"
        assert timeout == 5
        return FakeApexResponse(_apex_pairs())

    monkeypatch.setattr(apex_http_provider.requests, "get", fake_get)
    provider = ApexHttpMarketDataProvider(base_url="http://apex.test", timeout_seconds=5)

    assert provider.get_supported_pairs() == ["EURUSD", "XAUUSD"]


def test_apex_provider_normalizes_candle_response(monkeypatch) -> None:
    def fake_get(url, params=None, timeout=None):
        if url.endswith("/pairs"):
            return FakeApexResponse(_apex_pairs())
        assert url == "http://apex.test/api/market-data/candles/EURUSD"
        assert params == {"timeframe": "1h", "limit": 50}
        return FakeApexResponse(
            {
                "pair": "EURUSD",
                "apex_symbol": "EUR_USD",
                "timeframe": "1h",
                "candles": _live_candles(50),
            }
        )

    monkeypatch.setattr(apex_http_provider.requests, "get", fake_get)
    provider = ApexHttpMarketDataProvider(base_url="http://apex.test", timeout_seconds=5)

    candles = provider.get_candles("EUR_USD", "1h", 50)

    assert len(candles) == 50
    assert set(candles[0]) == {"timestamp", "open", "high", "low", "close"}
    assert isinstance(candles[0]["close"], float)


def test_apex_provider_detects_unavailable_candle_response(monkeypatch) -> None:
    ApexHttpMarketDataProvider.clear_cache()

    def fake_get(url, params=None, timeout=None):
        if url.endswith("/pairs"):
            return FakeApexResponse(_apex_pairs())
        return FakeApexResponse(
            {
                "pair": "EURUSD",
                "apex_symbol": "EUR_USD",
                "timeframe": "1h",
                "available": False,
                "count": 0,
                "candles": [],
                "error": "MetaApi credentials are not configured. Candle data is unavailable.",
                "hint": "Check MetaApi credentials, broker symbol mapping and timeframe support.",
            }
        )

    monkeypatch.setattr(apex_http_provider.requests, "get", fake_get)
    provider = ApexHttpMarketDataProvider(base_url="http://apex.test", timeout_seconds=5)

    try:
        provider.get_candles("EURUSD", "1h", 50)
    except ApexCandleUnavailableError as exc:
        assert exc.pair == "EURUSD"
        assert exc.timeframe == "1h"
        assert "Candle data is unavailable" in exc.message
        assert "broker symbol mapping" in (exc.hint or "")
    else:
        raise AssertionError("Expected ApexCandleUnavailableError")


def test_apex_provider_latest_price_response(monkeypatch) -> None:
    def fake_get(url, params=None, timeout=None):
        if url.endswith("/pairs"):
            return FakeApexResponse(_apex_pairs())
        assert url == "http://apex.test/api/market-data/live-quote/EURUSD"
        return FakeApexResponse(
            {
                "pair": "EURUSD",
                "apex_symbol": "EUR_USD",
                "bid": 1.1,
                "ask": 1.1002,
                "mid": 1.1001,
                "spread": 0.0002,
                "spread_pips": 2.0,
                "spread_unit": "pips",
                "broker_tick": True,
                "tradable": True,
                "source": "BROKER",
                "timestamp": "2026-01-01T00:00:00+00:00",
            }
        )

    monkeypatch.setattr(apex_http_provider.requests, "get", fake_get)
    provider = ApexHttpMarketDataProvider(base_url="http://apex.test", timeout_seconds=5)

    assert provider.get_latest_price("EUR/USD") == 1.1001
    assert provider.latest_metadata["EURUSD"]["bid"] == 1.1
    assert provider.latest_metadata["EURUSD"]["broker_tick"] is True
    assert provider.latest_metadata["EURUSD"]["spread_unit"] == "pips"
    assert provider.latest_metadata["EURUSD"]["source"] == "BROKER"


def test_apex_provider_redacts_auth_tokens_from_errors(monkeypatch) -> None:
    raw_jwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.secretPayloadForTest.abc"

    def fake_get(url, params=None, timeout=None):
        raise apex_http_provider.requests.ConnectionError(f"auth-token: {raw_jwt}")

    monkeypatch.setattr(apex_http_provider.requests, "get", fake_get)
    provider = ApexHttpMarketDataProvider(base_url="http://apex.test", timeout_seconds=5)

    try:
        provider.get_supported_pairs()
    except Exception as exc:
        message = str(exc)
    else:
        raise AssertionError("Expected provider error")

    assert raw_jwt not in message
    assert "auth-token: <redacted>" in message
    assert "<redacted>" in message


def test_market_data_status_reflects_apex_http_mode(monkeypatch) -> None:
    candle_calls = []

    def fake_get(url, params=None, timeout=None):
        if "/candles/" in url:
            candle_calls.append(url)
            return FakeApexResponse({"candles": _live_candles(50), "available": True})
        return FakeApexResponse(_apex_pairs())

    monkeypatch.setattr(settings, "market_data_mode", "apex_http")
    monkeypatch.setattr(settings, "apex_data_base_url", "http://apex.test")
    monkeypatch.setattr(apex_http_provider.requests, "get", fake_get)

    status = get_market_data_status()

    assert status["mode"] == "apex_http"
    assert status["provider"] == "ApexHttpMarketDataProvider"
    assert status["apex_base_url"] == "http://apex.test"
    assert status["apex_timeout_seconds"] == settings.apex_data_timeout_seconds
    assert status["live_ready"] is True
    assert status["supported_pairs"] == ["EURUSD", "XAUUSD"]
    assert "Using Apex platform market data endpoints" in status["message"]
    assert status["validation"]["usable_pairs"] == ["EURUSD", "XAUUSD"]
    assert candle_calls == []


def test_apex_timeout_env_override_is_reflected_in_status_and_provider(monkeypatch) -> None:
    seen_timeouts = []

    def fake_get(url, params=None, timeout=None):
        seen_timeouts.append(timeout)
        return FakeApexResponse(_apex_pairs())

    monkeypatch.setattr(settings, "market_data_mode", "apex_http")
    monkeypatch.setattr(settings, "apex_data_base_url", "http://apex.test")
    monkeypatch.setenv("APEX_DATA_TIMEOUT_SECONDS", "20")
    monkeypatch.setattr(apex_http_provider.requests, "get", fake_get)

    provider = get_market_data_provider()
    status = get_market_data_status()

    assert isinstance(provider, ApexHttpMarketDataProvider)
    assert provider.timeout_seconds == 20
    assert status["apex_timeout_seconds"] == 20
    assert seen_timeouts
    assert all(timeout == 20 for timeout in seen_timeouts)


def test_market_data_status_keeps_apex_http_validation_lightweight(monkeypatch) -> None:
    candle_calls = []

    def fake_get(url, params=None, timeout=None):
        if "/candles/" in url:
            candle_calls.append(url)
            return FakeApexResponse(
                {
                    "available": False,
                    "count": 0,
                    "candles": [],
                    "error": "MetaApi credentials are not configured. Candle data is unavailable.",
                }
            )
        return FakeApexResponse(_apex_pairs())

    monkeypatch.setattr(settings, "market_data_mode", "apex_http")
    monkeypatch.setattr(settings, "apex_data_base_url", "http://apex.test")
    monkeypatch.setattr(apex_http_provider.requests, "get", fake_get)

    status = get_market_data_status()

    assert status["mode"] == "apex_http"
    assert status["live_ready"] is True
    assert status["supported_pairs"] == ["EURUSD", "XAUUSD"]
    assert status["validation"]["usable_pairs"] == ["EURUSD", "XAUUSD"]
    assert status["validation"]["unavailable_pairs"] == []
    assert candle_calls == []


def test_pairs_endpoint_respects_apex_supported_pairs(monkeypatch) -> None:
    def fake_get(url, params=None, timeout=None):
        return FakeApexResponse(_apex_pairs())

    monkeypatch.setattr(settings, "market_data_mode", "apex_http")
    monkeypatch.setattr(settings, "apex_data_base_url", "http://apex.test")
    monkeypatch.setattr(apex_http_provider.requests, "get", fake_get)

    response = client.get("/api/v1/pairs")

    assert response.status_code == 200
    assert response.json()["pairs"] == ["EURUSD", "XAUUSD"]


def test_apex_provider_caches_successful_candles(monkeypatch) -> None:
    ApexHttpMarketDataProvider.clear_cache()
    calls = {"candles": 0}

    def fake_get(url, params=None, timeout=None):
        if url.endswith("/pairs"):
            return FakeApexResponse(_apex_pairs())
        if "/candles/" in url:
            calls["candles"] += 1
            return FakeApexResponse({"candles": _live_candles(50), "available": True})
        raise AssertionError(f"Unexpected URL {url}")

    monkeypatch.setattr(apex_http_provider.requests, "get", fake_get)
    provider = ApexHttpMarketDataProvider(base_url="http://apex.test", timeout_seconds=5)

    first = provider.get_candles("EURUSD", "1h", 50)
    second = provider.get_candles("EURUSD", "1h", 50)

    assert len(first) == 50
    assert second == first
    assert calls["candles"] == 1


def test_signals_returns_data_unavailable_items_for_apex_missing_candles(monkeypatch) -> None:
    def fake_get(url, params=None, timeout=None):
        if url.endswith("/pairs"):
            return FakeApexResponse(
                {
                    "pairs": [
                        {"apex_symbol": "EUR_USD", "engine_symbol": "EURUSD", "display": "EUR/USD", "category": "FX"}
                    ]
                }
            )
        if "/candles/" in url:
            return FakeApexResponse(
                {
                    "available": False,
                    "count": 0,
                    "candles": [],
                    "error": "MetaApi credentials are not configured. Candle data is unavailable.",
                    "hint": "Check MetaApi credentials, broker symbol mapping and timeframe support.",
                }
            )
        return FakeApexResponse({})

    monkeypatch.setattr(settings, "market_data_mode", "apex_http")
    monkeypatch.setattr(settings, "apex_data_base_url", "http://apex.test")
    monkeypatch.setattr(apex_http_provider.requests, "get", fake_get)

    response = client.get("/api/v1/signals")
    payload = response.json()

    assert response.status_code == 200
    assert payload["count"] == len(SUPPORTED_TIMEFRAMES)
    signal = payload["signals"][0]
    assert signal["pair"] == "EURUSD"
    assert signal["status"] == "DATA_UNAVAILABLE"
    assert signal["direction"] == "NEUTRAL"
    assert signal["signal_strength"] == "NO_DATA"
    assert signal["confidence"] == 0
    assert signal["data_available"] is False
    assert "Candle data unavailable from Apex provider" in signal["reason"][0]


def test_signals_timeout_on_one_pair_does_not_fail_endpoint(monkeypatch) -> None:
    ApexHttpMarketDataProvider.clear_cache()

    def fake_get(url, params=None, timeout=None):
        if url.endswith("/pairs"):
            return FakeApexResponse(
                {
                    "pairs": [
                        {"apex_symbol": "EUR_USD", "engine_symbol": "EURUSD", "display": "EUR/USD", "category": "FX"},
                        {"apex_symbol": "XAU_USD", "engine_symbol": "XAUUSD", "display": "XAU/USD", "category": "METAL"},
                    ]
                }
            )
        if "/candles/EURUSD" in url:
            return FakeApexResponse({"candles": _live_candles(250), "available": True})
        if "/candles/XAUUSD" in url:
            raise apex_http_provider.requests.Timeout("timed out")
        return FakeApexResponse({})

    monkeypatch.setattr(settings, "market_data_mode", "apex_http")
    monkeypatch.setattr(settings, "apex_data_base_url", "http://apex.test")
    monkeypatch.setattr(settings, "apex_data_timeout_seconds", 15)
    monkeypatch.setattr(apex_http_provider.requests, "get", fake_get)

    response = client.get("/api/v1/signals?timeframe=1h")
    payload = response.json()

    assert response.status_code == 200
    assert payload["count"] == 2
    by_pair = {signal["pair"]: signal for signal in payload["signals"]}
    assert by_pair["EURUSD"]["data_available"] is True
    assert by_pair["XAUUSD"]["status"] == "DATA_UNAVAILABLE"
    assert by_pair["XAUUSD"]["signal_strength"] == "NO_DATA"
    assert by_pair["XAUUSD"]["confidence"] == 0


def test_stale_apex_candles_return_data_stale_not_actionable(monkeypatch) -> None:
    ApexHttpMarketDataProvider.clear_cache()

    def fake_get(url, params=None, timeout=None):
        if url.endswith("/pairs"):
            return FakeApexResponse(_apex_pairs())
        if "/candles/EURUSD" in url:
            return FakeApexResponse({"candles": _stale_candles(250), "available": True})
        return FakeApexResponse({})

    monkeypatch.setattr(settings, "market_data_mode", "apex_http")
    monkeypatch.setattr(settings, "apex_data_base_url", "http://apex.test")
    monkeypatch.setattr(apex_http_provider.requests, "get", fake_get)

    response = client.get("/api/v1/signals?timeframe=1h&pair=EURUSD")
    payload = response.json()
    signal = payload["signals"][0]

    assert response.status_code == 200
    assert signal["signal_id"] == "EURUSD-1h-DATA_STALE"
    assert signal["data_available"] is False
    assert signal["stale_analysis"] is True
    assert signal["publish_eligible"] is False
    assert signal["qa_status"] == "FAIL"
    assert signal["final_decision"]["final_verdict"] == "NO_TRADE"


def test_scanner_skips_apex_data_unavailable_items(monkeypatch) -> None:
    ApexHttpMarketDataProvider.clear_cache()

    def fake_get(url, params=None, timeout=None):
        if url.endswith("/pairs"):
            return FakeApexResponse(
                {
                    "pairs": [
                        {"apex_symbol": "EUR_USD", "engine_symbol": "EURUSD", "display": "EUR/USD", "category": "FX"}
                    ]
                }
            )
        if "/candles/" in url:
            return FakeApexResponse(
                {
                    "available": False,
                    "count": 0,
                    "candles": [],
                    "error": "Provider history is unavailable.",
                }
            )
        return FakeApexResponse({})

    monkeypatch.setattr(settings, "market_data_mode", "apex_http")
    monkeypatch.setattr(settings, "apex_data_base_url", "http://apex.test")
    monkeypatch.setattr(apex_http_provider.requests, "get", fake_get)

    response = client.get("/api/v1/scanner?timeframe=1h")
    payload = response.json()

    assert response.status_code == 200
    assert payload["count"] == 0
    assert payload["opportunities"] == []


def test_apex_http_status_is_controlled_when_apex_is_down(monkeypatch) -> None:
    def fake_get(url, params=None, timeout=None):
        raise apex_http_provider.requests.ConnectionError("connection refused")

    monkeypatch.setattr(settings, "market_data_mode", "apex_http")
    monkeypatch.setattr(settings, "apex_data_base_url", "http://apex.test")
    monkeypatch.setattr(apex_http_provider.requests, "get", fake_get)

    status = get_market_data_status()

    assert status["mode"] == "apex_http"
    assert status["provider"] == "ApexHttpMarketDataProvider"
    assert status["live_ready"] is False
    assert status["supported_pairs"] == []
    assert "Apex platform market data endpoints are unavailable" in status["message"]
