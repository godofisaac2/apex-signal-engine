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
        "confidence_band": "HIGH_CONVICTION",
        "qa_status": "PASS",
        "data_available": True,
        "severe_conflict": False,
        "spread_status": "NORMAL",
        "price_reconciliation_status": "PASS",
        "invalidation": "Signal invalidates below stop loss.",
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
    assert "Confidence band: HIGH_CONVICTION" in message
    assert "QA status: PASS" in message
    assert "Quality grade: A" in message
    assert "Entry: 1.27138" in message
    assert "Stop Loss: 1.27022" in message
    assert "Take Profit 1: 1.27254" in message
    assert "Take Profit 2: 1.2737" in message
    assert "Risk reward: 1:2.0" in message
    assert "Spread status: NORMAL" in message
    assert "Key reason summary:" in message
    assert "Invalidation: Signal invalidates below stop loss." in message
    assert "Timestamp:" in message
    assert "Risk level: LOW" in message
    assert "Decision-support signal only. Manage risk appropriately." in message


def test_send_signal_rejects_publish_ineligible_signal() -> None:
    response = client.post(
        "/api/v1/telegram/send-signal",
        json=_eligible_signal(publish_eligible=False),
    )

    payload = response.json()

    assert response.status_code == 200
    assert payload["success"] is False
    assert "not publish eligible" in " ".join(payload["publish_blockers"])


def test_send_signal_rejects_low_confidence_signal() -> None:
    response = client.post(
        "/api/v1/telegram/send-signal",
        json=_eligible_signal(confidence=70, confidence_band="MODERATE"),
    )
    payload = response.json()

    assert response.status_code == 200
    assert payload["success"] is False
    assert any("confidence must be at least 80" in blocker for blocker in payload["publish_blockers"])
    assert any("confidence band" in blocker for blocker in payload["publish_blockers"])


def test_dry_run_success_for_eligible_signal(monkeypatch) -> None:
    monkeypatch.setattr(settings, "telegram_dry_run", True)

    result = send_signal_to_telegram(_eligible_signal())

    assert result["success"] is True
    assert result["dry_run"] is True
    assert result["telegram_response"] is None
    assert result["publish_blockers"] == []
    assert "🚨 Apex AI Signal" in result["message"]


def test_send_signal_endpoint_response_shape(monkeypatch) -> None:
    monkeypatch.setattr(settings, "telegram_dry_run", True)

    response = client.post("/api/v1/telegram/send-signal", json=_eligible_signal())
    payload = response.json()

    assert response.status_code == 200
    assert set(payload) == {"success", "dry_run", "message", "telegram_response", "error", "publish_blockers"}
    assert payload["success"] is True
    assert payload["dry_run"] is True
    assert payload["telegram_response"] is None
    assert payload["error"] is None
    assert payload["publish_blockers"] == []


def test_send_signal_rejects_severe_conflict_signal() -> None:
    response = client.post(
        "/api/v1/telegram/send-signal",
        json=_eligible_signal(severe_conflict=True),
    )
    payload = response.json()

    assert response.status_code == 200
    assert payload["success"] is False
    assert any("severe conflict" in blocker for blocker in payload["publish_blockers"])


def test_send_signal_rejects_failed_reconciliation() -> None:
    response = client.post(
        "/api/v1/telegram/send-signal",
        json=_eligible_signal(price_reconciliation_status="FAIL"),
    )
    payload = response.json()

    assert response.status_code == 200
    assert payload["success"] is False
    assert any("reconciliation failed" in blocker for blocker in payload["publish_blockers"])


def test_telegram_responses_do_not_expose_secrets(monkeypatch) -> None:
    monkeypatch.setattr(settings, "telegram_bot_token", "SECRET_TOKEN")
    monkeypatch.setattr(settings, "telegram_chat_id", "SECRET_CHAT")
    monkeypatch.setattr(settings, "telegram_dry_run", True)

    payload = client.post("/api/v1/telegram/send-signal", json=_eligible_signal()).json()
    response_text = str(payload)

    assert "SECRET_TOKEN" not in response_text
    assert "SECRET_CHAT" not in response_text
