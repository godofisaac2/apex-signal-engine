from fastapi.testclient import TestClient

from app.main import app
from app.services.market_data_service import SUPPORTED_TIMEFRAMES
from app.services.signal_service import get_signal
from app.services.technical_summary_service import (
    SUMMARY_BUY,
    SUMMARY_NEUTRAL,
    SUMMARY_SELL,
    SUMMARY_STRONG_BUY,
    SUMMARY_STRONG_SELL,
    build_multi_timeframe_decision,
    classify_technical_summary,
    get_multi_timeframe_summary,
)


client = TestClient(app)


def _indicator_snapshot(
    latest_close: float = 100,
    sma: float = 100,
    ema: float = 100,
    rsi: float = 50,
    macd_value: float = 0,
    macd_signal: float = 0,
    macd_histogram: float = 0,
    stochastic_k: float = 50,
    stochastic_d: float = 50,
    adx: float = 15,
) -> dict:
    return {
        "calculated_timestamp": "2026-01-01T00:00:00+00:00",
        "latest_close": latest_close,
        "sma": sma,
        "ema": ema,
        "rsi": rsi,
        "macd": {
            "value": macd_value,
            "signal": macd_signal,
            "histogram": macd_histogram,
        },
        "atr": 1.0,
        "stochastic": {
            "k": stochastic_k,
            "d": stochastic_d,
        },
        "adx": adx,
    }


def test_strong_buy_classification_thresholds() -> None:
    summary = classify_technical_summary(
        _indicator_snapshot(
            latest_close=110,
            sma=100,
            ema=101,
            rsi=60,
            macd_value=2,
            macd_signal=1,
            macd_histogram=1,
            stochastic_k=60,
            stochastic_d=50,
            adx=30,
        )
    )

    assert summary["moving_average_summary"] == SUMMARY_BUY
    assert summary["indicator_summary"] == SUMMARY_STRONG_BUY
    assert summary["overall_summary"] == SUMMARY_STRONG_BUY


def test_neutral_classification_thresholds() -> None:
    summary = classify_technical_summary(_indicator_snapshot())

    assert summary["moving_average_summary"] == SUMMARY_NEUTRAL
    assert summary["indicator_summary"] == SUMMARY_NEUTRAL
    assert summary["overall_summary"] == SUMMARY_NEUTRAL


def test_strong_sell_classification_thresholds() -> None:
    summary = classify_technical_summary(
        _indicator_snapshot(
            latest_close=90,
            sma=100,
            ema=99,
            rsi=40,
            macd_value=-2,
            macd_signal=-1,
            macd_histogram=-1,
            stochastic_k=40,
            stochastic_d=50,
            adx=30,
        )
    )

    assert summary["moving_average_summary"] == SUMMARY_SELL
    assert summary["indicator_summary"] == SUMMARY_STRONG_SELL
    assert summary["overall_summary"] == SUMMARY_STRONG_SELL


def test_isolated_rsi_extremes_do_not_override_other_neutral_components() -> None:
    oversold = classify_technical_summary(_indicator_snapshot(rsi=25))
    overbought = classify_technical_summary(_indicator_snapshot(rsi=75))

    assert oversold["indicator_summary"] == SUMMARY_NEUTRAL
    assert overbought["indicator_summary"] == SUMMARY_NEUTRAL


def test_technical_summary_endpoint_returns_reasons() -> None:
    response = client.get("/api/v1/technical-summary/EURUSD?timeframe=1h")
    payload = response.json()

    assert response.status_code == 200
    assert payload["pair"] == "EURUSD"
    assert payload["timeframe"] == "1h"
    assert payload["overall_summary"] in {
        SUMMARY_STRONG_BUY,
        SUMMARY_BUY,
        SUMMARY_NEUTRAL,
        SUMMARY_SELL,
        SUMMARY_STRONG_SELL,
    }
    assert isinstance(payload["confidence"], int)
    assert 0 <= payload["confidence"] <= 100
    assert isinstance(payload["score"], int)
    assert set(payload["scoring_breakdown"]) == {
        "trend_score",
        "moving_average_score",
        "indicator_score",
        "momentum_score",
        "volatility_quality_score",
        "combined_score",
    }
    assert payload["reasons"]["moving_average"]
    assert payload["reasons"]["indicators"]
    assert payload["reasons"]["overall"]
    assert payload["primary_timeframe"] == "1h"
    assert payload["decision"] in {"TRADE", "WAIT", "REVIEW", "AVOID"}
    assert {row["timeframe"] for row in payload["timeframe_breakdown"]} == set(SUPPORTED_TIMEFRAMES)
    for field in ["summary", "what_this_means", "key_risks", "next_confirmation_to_watch"]:
        assert field in payload


def test_signal_and_technical_summary_primary_qa_are_consistent(monkeypatch) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "market_data_mode", "mock")

    signal = get_signal(pair="EURUSD", timeframe="1h")
    summary = client.get("/api/v1/technical-summary/EURUSD?timeframe=1h").json()
    primary_row = next(row for row in summary["timeframe_breakdown"] if row["timeframe"] == "1h")

    assert summary["primary_signal_confidence"] == signal["confidence"]
    assert summary["primary_signal_qa_status"] == signal["qa_status"]
    assert primary_row["confidence"] == signal["confidence"]
    assert primary_row["qa_status"] == signal["qa_status"]
    assert primary_row["publish_eligible"] == signal["publish_eligible"]
    assert primary_row["publish_blockers"] == signal["publish_blockers"]
    assert isinstance(summary["mtf_adjusted_confidence"], int)
    assert summary["mtf_decision"] == summary["decision"]


def test_multi_timeframe_summary_endpoint_returns_all_timeframes() -> None:
    response = client.get("/api/v1/technical-summary/EURUSD/multi-timeframe")
    payload = response.json()

    assert response.status_code == 200
    assert payload["pair"] == "EURUSD"
    assert {row["timeframe"] for row in payload["rows"]} == set(SUPPORTED_TIMEFRAMES)
    assert payload["multi_timeframe_bias"] in {"Bullish", "Bearish", "Neutral", "Mixed"}
    assert "timeframes" not in payload
    for row in payload["rows"]:
        assert {"timeframe", "overall_summary", "moving_average_summary", "indicator_summary", "score"}.issubset(row)
        for field in [
            "confidence",
            "raw_confidence",
            "confidence_band",
            "qa_status",
            "conflict_count",
            "severe_conflict",
            "late_entry_warning",
            "publish_blockers",
            "publish_eligible",
            "trend_state",
            "momentum_state",
            "volatility_state",
            "signal_strength",
        ]:
            assert field in row
        assert isinstance(row["score"], int)


def _summary(overall: str, confidence: int = 82, score: int = 70) -> dict:
    direction = 1 if overall in {SUMMARY_STRONG_BUY, SUMMARY_BUY} else -1 if overall in {SUMMARY_STRONG_SELL, SUMMARY_SELL} else 0
    return {
        "pair": "EURUSD",
        "timeframe": "1h",
        "calculated_timestamp": "2026-01-01T00:00:00+00:00",
        "latest_close": 1.1,
        "moving_average_summary": overall,
        "indicator_summary": overall,
        "overall_summary": overall,
        "score": score * direction if direction else 0,
        "confidence": confidence,
        "scoring_breakdown": {
            "trend_score": 18 * direction,
            "moving_average_score": 22 * direction,
            "indicator_score": 20 * direction,
            "momentum_score": 12 * direction,
            "volatility_quality_score": 6 if direction else 0,
            "combined_score": score * direction if direction else 0,
        },
        "reasons": {
            "moving_average": ["Moving averages are aligned."],
            "indicators": ["Indicators confirm direction."],
            "overall": ["Overall structure is aligned."],
        },
    }


def test_aligned_multi_timeframe_setup_returns_trade() -> None:
    summaries = {tf: _summary(SUMMARY_STRONG_BUY, confidence=84) for tf in SUPPORTED_TIMEFRAMES}

    decision = build_multi_timeframe_decision(
        pair="EURUSD",
        primary_timeframe="1h",
        summaries=summaries,
        tradability={"tradable": True, "spread_status": "NORMAL", "price_reconciliation_status": "PASS"},
    )

    assert decision["decision"] == "TRADE"
    assert decision["alignment_score"] == 100
    assert decision["mtf_conflict"] is False


def test_higher_timeframe_conflict_returns_review_or_avoid() -> None:
    summaries = {
        "5m": _summary(SUMMARY_BUY, confidence=76),
        "15m": _summary(SUMMARY_BUY, confidence=76),
        "1h": _summary(SUMMARY_STRONG_BUY, confidence=84),
        "4h": _summary(SUMMARY_SELL, confidence=76),
        "1d": _summary(SUMMARY_STRONG_SELL, confidence=84),
    }

    decision = build_multi_timeframe_decision(
        pair="EURUSD",
        primary_timeframe="1h",
        summaries=summaries,
        tradability={"tradable": True, "spread_status": "NORMAL", "price_reconciliation_status": "PASS"},
    )

    assert decision["mtf_conflict"] is True
    assert decision["decision"] in {"REVIEW", "AVOID"}


def test_multi_timeframe_decision_labels_primary_and_adjusted_confidence() -> None:
    summaries = {
        "5m": _summary(SUMMARY_BUY, confidence=76),
        "15m": _summary(SUMMARY_BUY, confidence=76),
        "1h": {
            **_summary(SUMMARY_STRONG_BUY, confidence=84),
            "primary_signal_confidence": 84,
            "primary_signal_qa_status": "PASS",
        },
        "4h": _summary(SUMMARY_SELL, confidence=76),
        "1d": _summary(SUMMARY_STRONG_SELL, confidence=84),
    }

    decision = build_multi_timeframe_decision(
        pair="EURUSD",
        primary_timeframe="1h",
        summaries=summaries,
        tradability={"tradable": True, "spread_status": "NORMAL", "price_reconciliation_status": "PASS"},
    )

    assert decision["primary_signal_confidence"] == 84
    assert decision["primary_signal_qa_status"] == "PASS"
    assert isinstance(decision["mtf_adjusted_confidence"], int)
    assert decision["mtf_adjusted_confidence"] != decision["primary_signal_confidence"]
    assert decision["mtf_decision"] == decision["decision"]


def test_weak_noisy_setup_returns_wait() -> None:
    summaries = {tf: _summary(SUMMARY_NEUTRAL, confidence=52, score=0) for tf in SUPPORTED_TIMEFRAMES}

    decision = build_multi_timeframe_decision(
        pair="EURUSD",
        primary_timeframe="1h",
        summaries=summaries,
        tradability={"tradable": True, "spread_status": "NORMAL", "price_reconciliation_status": "PASS"},
    )

    assert decision["decision"] == "WAIT"
    assert decision["lower_timeframe_bias"] == "Neutral"
    assert decision["higher_timeframe_bias"] == "Neutral"


def test_technical_summary_returns_partial_response_when_d1_fails(monkeypatch) -> None:
    from app.services import technical_summary_service as svc

    def fake_single(pair: str, timeframe: str) -> dict:
        if timeframe == "1d":
            raise RuntimeError("D1 timeout")
        return _summary(SUMMARY_BUY if timeframe == "1h" else SUMMARY_NEUTRAL, confidence=82)

    monkeypatch.setattr(svc, "_get_single_timeframe_summary", fake_single)

    payload = get_multi_timeframe_summary("EURUSD")

    assert payload["partial"] is True
    d1 = next(row for row in payload["rows"] if row["timeframe"] == "1d")
    assert d1["status"] == "DATA_UNAVAILABLE"
    assert d1["data_available"] is False
    assert d1["timeframe_role"] == "macro_context"
    assert any("1d context unavailable" in warning["message"] for warning in payload["warnings"])


def test_partial_technical_summary_frontend_safe_payload_has_critical_fields(monkeypatch) -> None:
    from app.services import technical_summary_service as svc
    from app.services.cache_service import signal_engine_cache

    def fake_single(pair: str, timeframe: str) -> dict:
        if timeframe == "1d":
            raise RuntimeError("D1 timeout")
        return _summary(SUMMARY_STRONG_BUY if timeframe == "1h" else SUMMARY_NEUTRAL, confidence=84)

    monkeypatch.setattr(svc, "_get_single_timeframe_summary", fake_single)
    signal_engine_cache.clear()

    payload = client.get("/api/v1/technical-summary/EURUSD?timeframe=1h").json()
    signal_engine_cache.clear()

    assert payload["partial"] is True
    assert payload["timeframe_roles"]["primary_setup"] == "1h"
    assert payload["final_decision"]["timeframe_roles"]["bias_filter"] == "4h"
    assert {row["timeframe"] for row in payload["timeframe_breakdown"]} == set(SUPPORTED_TIMEFRAMES)
    for row in payload["timeframe_breakdown"]:
        for field in ("timeframe", "timeframe_role", "status", "data_available", "direction", "confidence", "qa_status"):
            assert field in row
