from fastapi.testclient import TestClient

import app.services.backtesting_service as backtesting_service
from app.main import app
from app.services.backtesting_service import BACKTEST_DISCLAIMER


client = TestClient(app)


EXPECTED_BACKTEST_KEYS = {
    "pair",
    "timeframe",
    "periods",
    "data_source",
    "fallback",
    "candle_count",
    "strategy",
    "initial_balance",
    "risk_per_trade",
    "net_pnl",
    "total_signals",
    "total_trades",
    "active_signals",
    "watchlist_signals",
    "no_trade_count",
    "wins",
    "winning_trades",
    "losses",
    "losing_trades",
    "loss_rate",
    "expired",
    "win_rate",
    "average_confidence",
    "profit_factor",
    "max_drawdown",
    "average_risk_reward",
    "expectancy",
    "equity_curve",
    "trades",
    "by_pair",
    "by_timeframe",
    "sample_trades",
    "disclaimer",
}


def test_backtest_endpoint_returns_expected_response_shape() -> None:
    response = client.post(
        "/api/v1/backtest",
        json={"pair": "EURUSD", "timeframe": "1h", "periods": 250},
    )
    payload = response.json()

    assert response.status_code == 200
    assert set(payload) == EXPECTED_BACKTEST_KEYS
    assert payload["pair"] == "EURUSD"
    assert payload["timeframe"] == "1h"
    assert payload["periods"] == 250
    assert "total_signals" in payload
    assert payload["data_source"]
    assert payload["fallback"] is False
    assert isinstance(payload["candle_count"], int)
    assert isinstance(payload["win_rate"], (int, float))
    assert isinstance(payload["net_pnl"], (int, float))
    assert isinstance(payload["equity_curve"], list)
    assert isinstance(payload["trades"], list)
    assert isinstance(payload["sample_trades"], list)
    assert payload["disclaimer"] == BACKTEST_DISCLAIMER


def test_backtest_sample_trade_shape_when_results_exist() -> None:
    payload = client.post(
        "/api/v1/backtest",
        json={"pair": "GBPUSD", "timeframe": "1h", "periods": 250, "include_no_trade": True},
    ).json()

    assert payload["sample_trades"]
    assert set(payload["sample_trades"][0]) == {
        "signal_id",
        "pair",
        "direction",
        "confidence",
        "entry",
        "stop_loss",
        "take_profit_1",
        "take_profit_2",
        "outcome_status",
        "r_multiple",
        "pnl",
    }


def test_backtest_min_confidence_filter_reduces_or_preserves_total_signals() -> None:
    baseline = client.post(
        "/api/v1/backtest",
        json={"timeframe": "1h", "periods": 250, "include_no_trade": True},
    ).json()
    filtered = client.post(
        "/api/v1/backtest",
        json={"timeframe": "1h", "periods": 250, "min_confidence": 80, "include_no_trade": True},
    ).json()

    assert filtered["total_signals"] <= baseline["total_signals"]
    assert all(trade["confidence"] >= 80 for trade in filtered["sample_trades"])


def test_backtest_summary_runs_default_all_pair_backtest() -> None:
    response = client.get("/api/v1/backtest/summary")
    payload = response.json()

    assert response.status_code == 200
    assert set(payload) == EXPECTED_BACKTEST_KEYS
    assert payload["pair"] == "ALL"
    assert payload["timeframe"] == "1h"
    assert payload["by_pair"]
    assert payload["by_timeframe"]


def test_backtest_rejects_invalid_direction() -> None:
    response = client.post("/api/v1/backtest", json={"direction": "NEUTRAL"})

    assert response.status_code == 400
    assert "direction must be BUY or SELL" in response.json()["detail"]


def test_backtest_uses_provider_candles(monkeypatch) -> None:
    calls = []

    def fake_candles(pair: str, timeframe: str, limit: int):
        calls.append((pair, timeframe, limit))
        return [
            {
                "timestamp": f"2026-01-01T00:{i:02d}:00+00:00",
                "open": 1.0 + i * 0.001,
                "high": 1.002 + i * 0.001,
                "low": 0.999 + i * 0.001,
                "close": 1.001 + i * 0.001,
            }
            for i in range(120)
        ]

    monkeypatch.setattr(backtesting_service, "get_candles", fake_candles)

    payload = backtesting_service.run_backtest(pair="EURUSD", timeframe="1h", periods=120)

    assert calls == [("EURUSD", "1h", 120)]
    assert payload["data_source"]
    assert payload["fallback"] is False
    assert payload["candle_count"] == 120
