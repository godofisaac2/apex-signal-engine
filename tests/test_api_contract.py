from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_openapi_and_docs_are_available() -> None:
    docs_response = client.get("/docs")
    openapi_response = client.get("/openapi.json")

    assert docs_response.status_code == 200
    assert openapi_response.status_code == 200
    assert openapi_response.json()["info"]["title"] == "Apex AI Signal Engine"


def test_main_api_endpoints_return_frontend_ready_payloads() -> None:
    endpoint_expectations = {
        "/api/v1/pairs": {"pairs"},
        "/api/v1/candles/EURUSD?timeframe=1h&limit=5": {"pair", "timeframe", "candles"},
        "/api/v1/indicators/EURUSD?timeframe=1h": {"pair", "timeframe", "latest_close", "macd"},
        "/api/v1/technical-summary/EURUSD?timeframe=1h": {"pair", "overall_summary", "reasons"},
        "/api/v1/technical-summary/EURUSD/multi-timeframe": {"pair", "rows", "multi_timeframe_bias"},
        "/api/v1/signals": {"count", "signals"},
        "/api/v1/scanner?timeframe=1h": {"count", "opportunities"},
    }

    for endpoint, expected_keys in endpoint_expectations.items():
        response = client.get(endpoint)

        assert response.status_code == 200
        assert expected_keys <= set(response.json().keys())


def test_signal_detail_endpoint_returns_signal_by_id() -> None:
    signals = client.get("/api/v1/signals").json()["signals"]
    signal_id = signals[0]["signal_id"]

    response = client.get(f"/api/v1/signals/{signal_id}")

    assert response.status_code == 200
    assert response.json()["signal_id"] == signal_id


def test_unsupported_pair_and_timeframe_errors_are_clear() -> None:
    unsupported_pair = client.get("/api/v1/candles/AUDUSD?timeframe=1h")
    unsupported_timeframe = client.get("/api/v1/indicators/EURUSD?timeframe=30m")

    assert unsupported_pair.status_code == 400
    assert "Unsupported pair 'AUDUSD'" in unsupported_pair.json()["detail"]
    assert unsupported_timeframe.status_code == 400
    assert "Unsupported timeframe '30m'" in unsupported_timeframe.json()["detail"]


def test_cors_preflight_allows_configured_origins() -> None:
    response = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "*"
