from fastapi.testclient import TestClient

from app.main import app
from app.services.cache_service import signal_engine_cache
from app.services.final_decision_service import build_final_trade_decision


client = TestClient(app)


def _ready_signal(**overrides):
    signal = {
        "pair": "EURUSD",
        "timeframe": "1h",
        "direction": "BUY",
        "confidence": 91,
        "qa_status": "PASS",
        "publish_eligible": True,
        "status": "ACTIVE",
        "entry": 1.1,
        "stop_loss": 1.095,
        "take_profit_1": 1.11,
        "take_profit_2": 1.12,
        "risk_reward": "1:2.0",
        "broker_tick": True,
        "price_source": "BROKER_LIVE",
        "quote_status": "BROKER_LIVE",
        "quote_fresh": True,
        "spread_status": "NORMAL",
        "price_reconciliation_status": "PASS",
        "severe_conflict": False,
        "late_entry_warning": False,
        "conflict_count": 0,
    }
    signal.update(overrides)
    return signal


def _mtf(h4="BUY", m15="BUY", d1="BUY"):
    return {
        "1h": _ready_signal(),
        "4h": {"direction": h4, "data_available": True},
        "15m": {"direction": m15, "data_available": True},
        "1d": {"direction": d1, "data_available": True},
    }


def test_trade_ready_requires_available_mtf_confirmation_by_default():
    decision = build_final_trade_decision(_ready_signal(), mtf_signals={})

    assert decision["final_verdict"] != "TRADE_READY"
    assert "MTF confirmation data is unavailable." in decision["risk_notes"]


def test_trade_ready_when_primary_pass_broker_live_and_mtf_aligned_or_neutral():
    aligned = build_final_trade_decision(_ready_signal(), mtf_signals=_mtf(h4="BUY", m15="BUY", d1="NEUTRAL"))
    neutral_h4 = build_final_trade_decision(_ready_signal(), mtf_signals=_mtf(h4="NEUTRAL", m15="BUY", d1="NEUTRAL"))

    assert aligned["final_verdict"] == "TRADE_READY"
    assert neutral_h4["final_verdict"] == "TRADE_READY"


def test_opposing_4h_blocks_as_mtf_conflict():
    decision = build_final_trade_decision(_ready_signal(), mtf_signals=_mtf(h4="SELL", m15="BUY", d1="NEUTRAL"))

    assert decision["final_verdict"] == "MTF_CONFLICT"


def test_opposing_15m_waits_for_entry():
    decision = build_final_trade_decision(_ready_signal(), mtf_signals=_mtf(h4="BUY", m15="SELL", d1="NEUTRAL"))

    assert decision["final_verdict"] == "WAIT_FOR_ENTRY"


def test_scanner_enriches_trade_plan_and_matches_canonical_decision(monkeypatch):
    import app.api.routes as routes

    signal_engine_cache.clear()
    canonical = _ready_signal()
    scanner_item = {
        key: value for key, value in canonical.items()
        if key not in {"entry", "stop_loss", "take_profit_1", "take_profit_2", "risk_reward"}
    }
    scanner_item.update({
        "signal_strength": "STRONG_BUY",
        "price": 1.1,
        "risk_level": "LOW",
        "confidence_band": "HIGH_CONVICTION",
        "publish_blockers": [],
        "quality_grade": "A",
        "data_available": True,
    })

    monkeypatch.setattr(routes, "scan_market", lambda **_kwargs: {
        "timeframe": "1h",
        "direction": None,
        "min_confidence": None,
        "count": 1,
        "opportunities": [scanner_item],
    })
    monkeypatch.setattr(routes, "get_signals", lambda **_kwargs: [canonical])
    monkeypatch.setattr(routes, "get_technical_matrix", lambda pair: {
        "matrix": [
            {"timeframe": "15m", "summary": "BUY", "data_available": True},
            {"timeframe": "1h", "summary": "STRONG_BUY", "data_available": True},
            {"timeframe": "4h", "summary": "NEUTRAL", "data_available": True},
            {"timeframe": "1d", "summary": "NEUTRAL", "data_available": True},
        ]
    })

    response = client.get("/api/v1/scanner?timeframe=1h")
    payload = response.json()

    assert response.status_code == 200
    item = payload["opportunities"][0]
    assert item["entry"] == canonical["entry"]
    assert item["stop_loss"] == canonical["stop_loss"]
    assert item["take_profit_1"] == canonical["take_profit_1"]
    assert item["final_decision"]["final_verdict"] == "TRADE_READY"
    assert "Execution plan is incomplete." not in item["final_decision"]["blocking_reasons"]
