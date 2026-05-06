from fastapi.testclient import TestClient

from app.main import app
from app.services.cache_service import signal_engine_cache
from app.services.technical_matrix_service import get_technical_matrix
from app.services.technical_summary_service import SUMMARY_BUY, SUMMARY_NEUTRAL


client = TestClient(app)


def _summary(timeframe: str, overall: str = SUMMARY_BUY) -> dict:
    return {
        "pair": "EURUSD",
        "timeframe": timeframe,
        "calculated_timestamp": "2026-01-01T00:00:00+00:00",
        "latest_close": 1.1,
        "primary_signal_confidence": 78,
        "primary_signal_qa_status": "PASS",
        "confidence_band": "MODERATE",
        "conflict_count": 0,
        "severe_conflict": False,
        "late_entry_warning": False,
        "publish_blockers": [],
        "publish_eligible": True,
        "quality_grade": "B",
        "moving_average_summary": overall,
        "indicator_summary": overall,
        "overall_summary": overall,
        "score": 20,
        "confidence": 78,
        "scoring_breakdown": {
            "trend_score": 5,
            "moving_average_score": 5,
            "indicator_score": 5,
            "momentum_score": 5,
            "volatility_quality_score": 0,
            "combined_score": 20,
        },
        "reasons": {"moving_average": [], "indicators": [], "overall": []},
        "data_available": True,
    }


def test_matrix_endpoint_normalizes_pair_and_contains_roles():
    signal_engine_cache.clear()
    response = client.get("/api/v1/technical/matrix?pair=EUR/USD")
    payload = response.json()

    assert response.status_code == 200
    assert payload["pair"] == "EURUSD"
    assert payload["display_symbol"] == "EUR/USD"
    assert {row["role"] for row in payload["matrix"]}.issuperset({"entry_confirmation", "primary_setup", "bias_filter", "macro_context"})


def test_matrix_endpoint_returns_partial_data_when_one_timeframe_fails(monkeypatch):
    from app.services import technical_matrix_service as svc

    signal_engine_cache.clear()

    def fake_single(pair: str, timeframe: str):
        if timeframe == "4h":
            raise RuntimeError("4h timeout")
        return _summary(timeframe, SUMMARY_NEUTRAL if timeframe == "1d" else SUMMARY_BUY)

    monkeypatch.setattr(svc, "_get_single_timeframe_summary", fake_single)
    payload = get_technical_matrix("EURUSD")

    assert payload["success"] is True
    assert payload["partial"] is True
    row = next(item for item in payload["matrix"] if item["timeframe"] == "4h")
    assert row["summary"] == "DATA_UNAVAILABLE"
    assert row["data_available"] is False


def test_matrix_cache_prevents_excessive_live_calls(monkeypatch):
    from app.services import technical_matrix_service as svc

    signal_engine_cache.clear()
    calls = {"count": 0}

    def fake_single(pair: str, timeframe: str):
        calls["count"] += 1
        return _summary(timeframe)

    monkeypatch.setattr(svc, "_get_single_timeframe_summary", fake_single)
    get_technical_matrix("EURUSD")
    first_count = calls["count"]
    get_technical_matrix("EURUSD")

    assert first_count <= 5
    assert calls["count"] == first_count


def test_matrix_payload_stable_when_30m_is_unsupported():
    signal_engine_cache.clear()
    payload = get_technical_matrix("EURUSD")
    row = next(item for item in payload["matrix"] if item["timeframe"] == "30m")

    required = [item for item in payload["matrix"] if item["timeframe"] in {"15m", "1h", "4h", "1d"}]
    assert row["summary"] == "DATA_UNAVAILABLE"
    assert row["data_available"] is False
    assert row.get("unsupported") is True
    assert payload["partial"] is any(not item["data_available"] for item in required)
    assert "overall" in payload
