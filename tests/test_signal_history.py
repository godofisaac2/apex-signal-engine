from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.schemas.history import HISTORY_PERFORMANCE_DISCLAIMER
from app.services.signal_history_service import clear_signal_history


client = TestClient(app)


PERFORMANCE_KEYS = {
    "total_signals",
    "active_signals",
    "watchlist_signals",
    "no_trade_signals",
    "telegram_sent_count",
    "wins",
    "losses",
    "open_signals",
    "win_rate",
    "average_confidence",
    "by_pair",
    "by_timeframe",
    "by_direction",
    "by_confidence_band",
    "by_qa_status",
    "by_publish_eligible",
    "by_signal_strength",
    "by_quality_grade",
    "recent_outcomes",
    "grade_distribution",
    "disclaimer",
}


def test_generated_signals_are_recorded_in_history() -> None:
    clear_signal_history()
    signals_payload = client.get("/api/v1/signals").json()
    history_payload = client.get("/api/v1/history/signals").json()

    assert signals_payload["signals"]
    assert history_payload["count"] == len(signals_payload["signals"])
    record = history_payload["signals"][0]
    assert {
        "signal_id",
        "pair",
        "timeframe",
        "direction",
        "signal_strength",
        "confidence",
        "confidence_band",
        "qa_status",
        "quality_grade",
        "status",
        "publish_eligible",
        "outcome_status",
        "sent_to_telegram",
        "warnings",
    } <= set(record)


def test_history_signal_filters_work() -> None:
    clear_signal_history()
    client.get("/api/v1/signals")

    payload = client.get("/api/v1/history/signals?pair=EURUSD&timeframe=1h&limit=10").json()

    assert payload["count"] == 1
    assert payload["signals"][0]["pair"] == "EURUSD"
    assert payload["signals"][0]["timeframe"] == "1h"


def test_history_performance_endpoint_returns_expected_keys() -> None:
    clear_signal_history()
    client.get("/api/v1/signals")

    response = client.get("/api/v1/history/performance")
    payload = response.json()

    assert response.status_code == 200
    assert set(payload) == PERFORMANCE_KEYS
    assert payload["total_signals"] > 0
    assert isinstance(payload["win_rate"], (int, float))
    assert isinstance(payload["average_confidence"], (int, float))
    assert payload["by_pair"]
    assert payload["by_timeframe"]
    assert payload["by_direction"]
    assert payload["by_confidence_band"]
    assert payload["by_qa_status"]
    assert payload["by_quality_grade"]
    assert isinstance(payload["recent_outcomes"], list)
    assert isinstance(payload["grade_distribution"], dict)
    assert payload["disclaimer"] == HISTORY_PERFORMANCE_DISCLAIMER


def test_signal_history_detail_endpoint_returns_record() -> None:
    clear_signal_history()
    signal = client.get("/api/v1/signals").json()["signals"][0]

    response = client.get(f"/api/v1/history/signals/{signal['signal_id']}")

    assert response.status_code == 200
    assert response.json()["signal_id"] == signal["signal_id"]


def test_telegram_send_updates_signal_history(monkeypatch) -> None:
    clear_signal_history()
    monkeypatch.setattr(settings, "telegram_dry_run", True)
    signals = client.get("/api/v1/signals").json()["signals"]
    eligible_signal = next(signal for signal in signals if signal["publish_eligible"])

    response = client.post("/api/v1/telegram/send-signal", json=eligible_signal)
    history = client.get(f"/api/v1/history/signals/{eligible_signal['signal_id']}").json()

    assert response.status_code == 200
    assert response.json()["dry_run"] is True
    assert history["sent_to_telegram"] is True
    assert history["telegram_status"] == "DRY_RUN"
    assert history["telegram_sent_at"] is not None


def test_scanner_records_generated_signals_in_history() -> None:
    clear_signal_history()
    client.get("/api/v1/scanner?timeframe=1h")

    payload = client.get("/api/v1/history/signals?timeframe=1h").json()

    assert payload["count"] > 0
    assert all(record["timeframe"] == "1h" for record in payload["signals"])
