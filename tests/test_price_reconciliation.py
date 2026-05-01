from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services.price_reconciliation_service import (
    STATUS_BLOCK_SIGNAL,
    STATUS_OK,
    STATUS_WARNING,
    calculate_deviation_pips,
    get_pip_size,
    reconcile_prices,
)


client = TestClient(app)


def test_pip_calculation_eurusd() -> None:
    assert get_pip_size("EURUSD") == 0.0001
    assert calculate_deviation_pips("EURUSD", 1.1000, 1.1003) == 3.0


def test_pip_calculation_usdjpy() -> None:
    assert get_pip_size("USDJPY") == 0.01
    assert calculate_deviation_pips("USDJPY", 150.00, 150.03) == 3.0


def test_deviation_status_ok() -> None:
    result = reconcile_prices(
        pair="EURUSD",
        timeframe="1h",
        primary_price=1.1000,
        reference_price=1.1002,
        max_allowed_pips=3,
    )

    assert result["status"] == STATUS_OK
    assert result["deviation_pips"] == 2.0


def test_deviation_status_warning_and_block_signal() -> None:
    warning = reconcile_prices(
        pair="EURUSD",
        timeframe="1h",
        primary_price=1.1000,
        reference_price=1.1004,
        max_allowed_pips=3,
    )
    blocked = reconcile_prices(
        pair="EURUSD",
        timeframe="1h",
        primary_price=1.1000,
        reference_price=1.1010,
        max_allowed_pips=3,
    )

    assert warning["status"] == STATUS_WARNING
    assert blocked["status"] == STATUS_BLOCK_SIGNAL


def test_reconciliation_endpoint_response_shape(monkeypatch) -> None:
    monkeypatch.setattr(settings, "market_data_mode", "mock")
    monkeypatch.setattr(settings, "reference_data_mode", "mock")
    monkeypatch.setattr(settings, "max_price_deviation_pips", 3)

    response = client.get("/api/v1/market-data/reconciliation/EURUSD?timeframe=1h")
    payload = response.json()

    assert response.status_code == 200
    assert payload["pair"] == "EURUSD"
    assert payload["timeframe"] == "1h"
    assert isinstance(payload["primary_price"], float)
    assert isinstance(payload["reference_price"], float)
    assert "deviation" in payload
    assert "deviation_pips" in payload
    assert payload["max_allowed_pips"] == 3.0
    assert payload["status"] == STATUS_OK
    assert "message" in payload


def test_signals_include_reconciliation_metadata_when_enabled(monkeypatch) -> None:
    monkeypatch.setattr(settings, "market_data_mode", "mock")
    monkeypatch.setattr(settings, "reference_data_mode", "mock")
    monkeypatch.setattr(settings, "enable_price_reconciliation", True)

    response = client.get("/api/v1/signals")
    signal = response.json()["signals"][0]

    assert response.status_code == 200
    assert signal["price_reconciliation_status"] == STATUS_OK
    assert signal["price_deviation_pips"] == 0.0
    assert signal["price_reconciliation_warning"] is None
