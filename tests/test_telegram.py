from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services.telegram_service import format_signal_message, send_signal_to_telegram


client = TestClient(app)


def _eligible_signal(**overrides) -> dict:
    signal = {
        "signal_id": "TEST-1h-20260101000000",
        "pair": "GBPUSD",
        "timeframe": "1h",
        "price": 1.27138,
        "direction": "BUY",
        "signal_strength": "STRONG_BUY",
        "confidence": 88,
        "entry": 1.27138,
        "stop_loss": 1.27022,
        "take_profit_1": 1.27254,
        "take_profit_2": 1.27370,
        "risk_reward": "1:2.0",
        "risk_level": "LOW",
        "reasons": ["Trend score: 18.", "MACD confirms bullish momentum."],
        "warnings": ["High confidence but monitor spread before entry."],
        "status": "ACTIVE",
        "quality_grade": "A",
        "publish_eligible": True,
        "scoring_breakdown": {
            "trend_score": 18,
            "moving_average_score": 30,
            "indicator_score": 42,
            "momentum_score": 7,
            "volatility_quality_score": 6,
            "risk_reward_score": 10,
            "combined_score": 113,
        },
    }
    signal.update(overrides)
    return signal


def test_telegram_message_formatter_includes_signal_details() -> None:
    message = format_signal_message(_eligible_signal())

    assert "🚨 Apex AI Signal" in message
    assert "Pair: GBPUSD" in message
    assert "Timeframe: 1h" in message
    assert "Direction: BUY" in message
    assert "Signal strength: STRONG_BUY" in message
    assert "Confidence: 88%" in message
    assert "Quality grade: A" in message
    assert "Entry: 1.27138" in message
    assert "Stop Loss: 1.27022" in message
    assert "Take Profit 1: 1.27254" in message
    assert "Take Profit 2: 1.2737" in message
    assert "Risk level: LOW" in message
    assert "Decision-support signal only. Manage risk appropriately." in message


def test_send_signal_rejects_publish_ineligible_signal() -> None:
    response = client.post(
        "/api/v1/telegram/send-signal",
        json=_eligible_signal(publish_eligible=False),
    )

    assert response.status_code == 400
    assert "not publish eligible" in response.json()["detail"]


def test_send_signal_rejects_low_confidence_signal() -> None:
    response = client.post(
        "/api/v1/telegram/send-signal",
        json=_eligible_signal(confidence=70),
    )

    assert response.status_code == 400
    assert "confidence must be at least 75" in response.json()["detail"]


def test_dry_run_success_for_eligible_signal(monkeypatch) -> None:
    monkeypatch.setattr(settings, "telegram_dry_run", True)

    result = send_signal_to_telegram(_eligible_signal())

    assert result["success"] is True
    assert result["dry_run"] is True
    assert result["telegram_response"] is None
    assert "🚨 Apex AI Signal" in result["message"]


def test_send_signal_endpoint_response_shape(monkeypatch) -> None:
    monkeypatch.setattr(settings, "telegram_dry_run", True)

    response = client.post("/api/v1/telegram/send-signal", json=_eligible_signal())
    payload = response.json()

    assert response.status_code == 200
    assert set(payload) == {"success", "dry_run", "message", "telegram_response", "error"}
    assert payload["success"] is True
    assert payload["dry_run"] is True
    assert payload["telegram_response"] is None
    assert payload["error"] is None
