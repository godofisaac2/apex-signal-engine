from fastapi.testclient import TestClient

import app.services.data_providers.apex_http_provider as apex_http_provider
from app.core.config import settings
from app.main import app


client = TestClient(app)


def test_root_endpoint() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.json() == {"message": "Apex AI Signal Engine"}


def test_health_endpoint() -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


class FakeApexResponse:
    def __init__(self, payload) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self._payload


def test_deep_health_returns_expected_structure_for_apex_http(monkeypatch) -> None:
    def fake_get(url, params=None, timeout=None):
        return FakeApexResponse(
            {
                "pairs": [
                    {"apex_symbol": "EUR_USD", "engine_symbol": "EURUSD"},
                    {"apex_symbol": "GBP_USD", "engine_symbol": "GBPUSD"},
                ]
            }
        )

    monkeypatch.setattr(settings, "market_data_mode", "apex_http")
    monkeypatch.setattr(settings, "apex_data_base_url", "http://apex.test")
    monkeypatch.setattr(settings, "apex_data_timeout_seconds", 20)
    monkeypatch.delenv("APEX_DATA_TIMEOUT_SECONDS", raising=False)
    monkeypatch.setattr(apex_http_provider.requests, "get", fake_get)

    response = client.get("/api/v1/health/deep")
    payload = response.json()

    assert response.status_code == 200
    assert payload["service"] == "apex-ai-signal-engine"
    assert payload["market_data_mode"] == "apex_http"
    assert payload["provider"] == "ApexHttpMarketDataProvider"
    assert payload["apex_base_url"] == "http://apex.test"
    assert payload["apex_timeout_seconds"] == 20
    assert payload["apex_connectivity"] is True
    assert payload["live_ready"] is True
    assert payload["supported_pairs"] == ["EURUSD", "GBPUSD"]
    assert payload["supported_timeframes"]
    assert payload["last_error"] is None
    assert payload["timeout_seconds"] == 20
    assert payload["last_provider_error"] is None
    assert payload["env_valid"] is True


def test_deep_health_validates_required_apex_http_env(monkeypatch) -> None:
    def fake_get(url, params=None, timeout=None):
        return FakeApexResponse({"pairs": [{"apex_symbol": "EUR_USD", "engine_symbol": "EURUSD"}]})

    monkeypatch.setattr(settings, "market_data_mode", "apex_http")
    monkeypatch.setattr(settings, "apex_data_base_url", "")
    monkeypatch.setattr(apex_http_provider.requests, "get", fake_get)

    payload = client.get("/api/v1/health/deep").json()

    assert payload["market_data_mode"] == "apex_http"
    assert payload["env_valid"] is False
    assert "APEX_DATA_BASE_URL is required" in payload["env_issues"][0]
    assert "APEX_DATA_BASE_URL is required" in payload["warnings"][0]


def test_deep_health_does_not_expose_secrets(monkeypatch) -> None:
    def fake_get(url, params=None, timeout=None):
        return FakeApexResponse({"pairs": [{"apex_symbol": "EUR_USD", "engine_symbol": "EURUSD"}]})

    secret_user = "secret-user"
    secret_password = "secret-password"
    secret_query = "secret-token"
    monkeypatch.setattr(settings, "market_data_mode", "apex_http")
    monkeypatch.setattr(
        settings,
        "apex_data_base_url",
        f"http://{secret_user}:{secret_password}@apex.test:8000?api_key={secret_query}",
    )
    monkeypatch.setattr(settings, "live_data_api_key", secret_query)
    monkeypatch.setattr(settings, "telegram_bot_token", "telegram-secret")
    monkeypatch.setattr(apex_http_provider.requests, "get", fake_get)

    response = client.get("/api/v1/health/deep")
    body = response.text
    payload = response.json()

    assert response.status_code == 200
    assert payload["apex_base_url"] == "http://apex.test:8000"
    assert secret_user not in body
    assert secret_password not in body
    assert secret_query not in body
    assert "telegram-secret" not in body
