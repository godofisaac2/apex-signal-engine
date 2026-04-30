from fastapi.testclient import TestClient

from app.main import app
from app.services.outcome_service import (
    OUTCOME_NO_TRADE,
    OUTCOME_STOP_LOSS_HIT,
    OUTCOME_TP1_HIT,
    evaluate_signal_outcome,
)
from app.services.signal_service import DIRECTION_BUY, DIRECTION_NEUTRAL, DIRECTION_SELL


client = TestClient(app)


def _signal(direction: str, **overrides) -> dict:
    signal = {
        "signal_id": f"TEST-{direction}-1h",
        "pair": "EURUSD",
        "timeframe": "1h",
        "direction": direction,
        "entry": 100.0,
        "stop_loss": 97.0 if direction == DIRECTION_BUY else 103.0,
        "take_profit_1": 103.0 if direction == DIRECTION_BUY else 97.0,
        "take_profit_2": 106.0 if direction == DIRECTION_BUY else 94.0,
        "status": "WATCHLIST",
        "created_at": "2026-01-01T00:00:00+00:00",
        "expires_at": "2026-01-02T00:00:00+00:00",
    }
    signal.update(overrides)
    return signal


def test_buy_signal_outcome_marks_tp1_hit() -> None:
    outcome = evaluate_signal_outcome(_signal(DIRECTION_BUY), current_price=103.5, track=False)

    assert outcome["outcome_status"] == OUTCOME_TP1_HIT
    assert outcome["current_price"] == 103.5


def test_buy_signal_outcome_marks_stop_loss_hit() -> None:
    outcome = evaluate_signal_outcome(_signal(DIRECTION_BUY), current_price=96.5, track=False)

    assert outcome["outcome_status"] == OUTCOME_STOP_LOSS_HIT


def test_sell_signal_outcome_marks_tp1_hit() -> None:
    outcome = evaluate_signal_outcome(_signal(DIRECTION_SELL), current_price=96.5, track=False)

    assert outcome["outcome_status"] == OUTCOME_TP1_HIT


def test_sell_signal_outcome_marks_stop_loss_hit() -> None:
    outcome = evaluate_signal_outcome(_signal(DIRECTION_SELL), current_price=103.5, track=False)

    assert outcome["outcome_status"] == OUTCOME_STOP_LOSS_HIT


def test_neutral_signal_outcome_returns_no_trade() -> None:
    outcome = evaluate_signal_outcome(
        _signal(
            DIRECTION_NEUTRAL,
            status="NO_TRADE",
            entry=None,
            stop_loss=None,
            take_profit_1=None,
            take_profit_2=None,
        ),
        current_price=100.0,
        track=False,
    )

    assert outcome["outcome_status"] == OUTCOME_NO_TRADE


def test_outcome_evaluate_endpoint_response_shape() -> None:
    response = client.post(
        "/api/v1/outcomes/evaluate",
        json={
            "signal": _signal(DIRECTION_BUY, signal_id="ENDPOINT-BUY-1h"),
            "current_price": 103.5,
        },
    )
    payload = response.json()

    assert response.status_code == 200
    assert set(payload) == {
        "signal_id",
        "pair",
        "timeframe",
        "direction",
        "entry",
        "stop_loss",
        "take_profit_1",
        "take_profit_2",
        "created_at",
        "expires_at",
        "current_price",
        "outcome_status",
    }
    assert payload["outcome_status"] == OUTCOME_TP1_HIT

    lookup = client.get("/api/v1/outcomes/ENDPOINT-BUY-1h")
    assert lookup.status_code == 200
    assert lookup.json()["signal_id"] == "ENDPOINT-BUY-1h"

    collection = client.get("/api/v1/outcomes")
    assert collection.status_code == 200
    assert collection.json()["count"] >= 1
