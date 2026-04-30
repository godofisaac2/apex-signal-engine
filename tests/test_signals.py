from fastapi.testclient import TestClient

from app.main import app
from app.services.signal_service import (
    DIRECTION_BUY,
    DIRECTION_NEUTRAL,
    DIRECTION_SELL,
    STATUS_ACTIVE,
    STATUS_NO_TRADE,
    STATUS_WATCHLIST,
    build_signal,
)
from app.services.technical_summary_service import SUMMARY_NEUTRAL, SUMMARY_STRONG_BUY, SUMMARY_STRONG_SELL


client = TestClient(app)


def _indicators(price: float = 100.0, atr: float = 2.0) -> dict:
    return {
        "calculated_timestamp": "2026-01-01T00:00:00+00:00",
        "latest_close": price,
        "atr": atr,
    }


def _technical_summary(summary: str) -> dict:
    return {
        "overall_summary": summary,
        "reasons": {
            "moving_average": ["Moving average reason."],
            "indicators": ["Indicator reason."],
            "overall": ["Overall reason."],
        },
    }


def test_buy_signal_structure_and_risk_reward_calculation() -> None:
    signal = build_signal(
        pair="EURUSD",
        timeframe="1h",
        indicators=_indicators(price=100.0, atr=2.0),
        technical_summary=_technical_summary(SUMMARY_STRONG_BUY),
    )

    assert set(signal.keys()) == {
        "signal_id",
        "pair",
        "timeframe",
        "price",
        "direction",
        "signal_strength",
        "confidence",
        "entry",
        "stop_loss",
        "take_profit_1",
        "take_profit_2",
        "risk_reward",
        "reasons",
        "invalidation",
        "status",
    }
    assert signal["direction"] == DIRECTION_BUY
    assert signal["status"] == STATUS_ACTIVE
    assert signal["entry"] == 100.0
    assert signal["stop_loss"] == 97.0
    assert signal["take_profit_1"] == 103.0
    assert signal["take_profit_2"] == 106.0
    assert signal["risk_reward"] == 2.0


def test_sell_signal_risk_reward_calculation() -> None:
    signal = build_signal(
        pair="EURUSD",
        timeframe="1h",
        indicators=_indicators(price=100.0, atr=2.0),
        technical_summary=_technical_summary(SUMMARY_STRONG_SELL),
    )

    assert signal["direction"] == DIRECTION_SELL
    assert signal["status"] == STATUS_ACTIVE
    assert signal["entry"] == 100.0
    assert signal["stop_loss"] == 103.0
    assert signal["take_profit_1"] == 97.0
    assert signal["take_profit_2"] == 94.0
    assert signal["risk_reward"] == 2.0


def test_neutral_signal_is_not_active_trade() -> None:
    signal = build_signal(
        pair="EURUSD",
        timeframe="1h",
        indicators=_indicators(price=100.0, atr=2.0),
        technical_summary=_technical_summary(SUMMARY_NEUTRAL),
    )

    assert signal["direction"] == DIRECTION_NEUTRAL
    assert signal["status"] == STATUS_NO_TRADE
    assert signal["entry"] is None
    assert signal["stop_loss"] is None
    assert signal["take_profit_1"] is None
    assert signal["take_profit_2"] is None
    assert signal["risk_reward"] is None


def test_signals_endpoint_returns_signal_collection() -> None:
    response = client.get("/api/v1/signals")
    payload = response.json()

    assert response.status_code == 200
    assert payload["count"] == len(payload["signals"])
    assert payload["signals"]
    assert payload["signals"][0]["direction"] in {DIRECTION_BUY, DIRECTION_SELL, DIRECTION_NEUTRAL}
    assert payload["signals"][0]["status"] in {STATUS_ACTIVE, STATUS_WATCHLIST, STATUS_NO_TRADE}


def test_signal_lookup_endpoint_returns_signal_by_id() -> None:
    signals_payload = client.get("/api/v1/signals").json()
    signal_id = signals_payload["signals"][0]["signal_id"]

    response = client.get(f"/api/v1/signals/{signal_id}")

    assert response.status_code == 200
    assert response.json()["signal_id"] == signal_id


def test_unknown_signal_lookup_returns_404() -> None:
    response = client.get("/api/v1/signals/UNKNOWN")

    assert response.status_code == 404
