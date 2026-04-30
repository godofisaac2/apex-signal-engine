from fastapi.testclient import TestClient

from app.main import app
from app.services.market_data_service import SUPPORTED_TIMEFRAMES
from app.services.technical_summary_service import (
    SUMMARY_BUY,
    SUMMARY_NEUTRAL,
    SUMMARY_SELL,
    SUMMARY_STRONG_BUY,
    SUMMARY_STRONG_SELL,
    classify_technical_summary,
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


def test_multi_timeframe_summary_endpoint_returns_all_timeframes() -> None:
    response = client.get("/api/v1/technical-summary/EURUSD/multi-timeframe")
    payload = response.json()

    assert response.status_code == 200
    assert payload["pair"] == "EURUSD"
    assert {row["timeframe"] for row in payload["rows"]} == set(SUPPORTED_TIMEFRAMES)
    assert payload["multi_timeframe_bias"] in {"Bullish", "Bearish", "Neutral", "Mixed"}
    assert "timeframes" not in payload
    for row in payload["rows"]:
        assert set(row.keys()) == {
            "timeframe",
            "overall_summary",
            "moving_average_summary",
            "indicator_summary",
            "score",
        }
        assert isinstance(row["score"], int)
