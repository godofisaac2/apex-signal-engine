from fastapi.testclient import TestClient
import pytest

import app.services.signal_service as signal_service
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
from app.services.technical_summary_service import SUMMARY_BUY, SUMMARY_NEUTRAL, SUMMARY_STRONG_BUY, SUMMARY_STRONG_SELL
from app.services.market_data_service import SUPPORTED_PAIRS, SUPPORTED_TIMEFRAMES


client = TestClient(app)


def _tradability(**overrides) -> dict:
    payload = {
        "live_bid": 99.99,
        "live_ask": 100.01,
        "live_mid": 100.0,
        "spread": 0.02,
        "spread_pips": 1.0,
        "spread_points": None,
        "xau_spread_points": None,
        "spread_unit": "pips",
        "normalized_spread": 1.0,
        "spread_status": "NORMAL",
        "price_reconciliation_status": "PASS",
        "price_deviation_pips": 0.0,
        "price_reconciliation_warning": None,
        "tradable": True,
        "price_source": "BROKER",
        "broker_tick": True,
    }
    payload.update(overrides)
    return payload


@pytest.fixture(autouse=True)
def _mock_tradability(monkeypatch):
    monkeypatch.setattr(signal_service, "assess_signal_tradability", lambda pair, timeframe, entry: _tradability())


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
        "timeframe_role",
        "primary_setup_timeframe",
        "bias_timeframe",
        "entry_confirmation_timeframe",
        "price",
        "direction",
        "signal_strength",
        "confidence",
        "entry",
        "stop_loss",
            "take_profit_1",
            "take_profit_2",
            "risk_reward",
            "risk_reward_tp1",
            "risk_reward_tp2",
            "risk_reward_target",
            "reasons",
        "invalidation",
        "status",
        "outcome_status",
        "scoring_breakdown",
        "quality_grade",
        "publish_eligible",
        "warnings",
        "data_available",
        "live_bid",
        "live_ask",
        "live_mid",
        "spread",
        "spread_pips",
        "spread_points",
        "xau_spread_points",
        "spread_unit",
        "normalized_spread",
        "spread_status",
        "price_reconciliation_status",
        "price_deviation_pips",
        "price_reconciliation_warning",
        "tradable",
        "price_source",
        "broker_tick",
        "qa_status",
        "conflict_count",
        "severe_conflict",
        "late_entry_warning",
        "confidence_band",
            "publish_blockers",
            "generated_at",
            "candle_timestamp",
            "latest_candle_timestamp",
            "candle_age_seconds",
            "freshness_threshold_seconds",
            "candle_fresh",
            "stale_analysis",
            "analysis_fresh",
            "data_status",
        }
    assert signal["direction"] == DIRECTION_BUY
    assert signal["status"] == STATUS_ACTIVE
    assert signal["outcome_status"] == "OPEN"
    assert signal["entry"] == 100.0
    assert signal["stop_loss"] == 97.0
    assert signal["take_profit_1"] == 103.0
    assert signal["take_profit_2"] == 106.0
    assert signal["risk_reward"] == "1:2"
    assert signal["risk_reward_tp1"] == "1:1"
    assert signal["risk_reward_tp2"] == "1:2"
    assert signal["risk_reward_target"] == "TP2"
    assert signal["confidence"] == 85
    assert signal["quality_grade"] == "A"
    assert signal["publish_eligible"] is True
    assert signal["tradable"] is True
    assert signal["spread_status"] == "NORMAL"
    assert signal["price_reconciliation_status"] == "PASS"
    assert signal["qa_status"] == "PASS"
    assert signal["confidence_band"] == "HIGH_CONVICTION"
    assert signal["publish_blockers"] == []
    assert signal["warnings"]
    assert set(signal["scoring_breakdown"]) == {
        "trend_score",
        "moving_average_score",
        "indicator_score",
        "momentum_score",
        "volatility_quality_score",
        "risk_reward_score",
        "conflict_penalty",
        "combined_score",
    }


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
    assert signal["risk_reward"] == "1:2"


def test_neutral_signal_is_not_active_trade() -> None:
    signal = build_signal(
        pair="EURUSD",
        timeframe="1h",
        indicators=_indicators(price=100.0, atr=2.0),
        technical_summary=_technical_summary(SUMMARY_NEUTRAL),
    )

    assert signal["direction"] == DIRECTION_NEUTRAL
    assert signal["status"] == STATUS_NO_TRADE
    assert signal["outcome_status"] == "NO_TRADE"
    assert signal["entry"] is None
    assert signal["stop_loss"] is None
    assert signal["take_profit_1"] is None
    assert signal["take_profit_2"] is None
    assert signal["risk_reward"] is None
    assert signal["publish_eligible"] is False
    assert signal["qa_status"] == "FAIL"
    assert signal["publish_blockers"]
    assert "No trade recommended due to neutral confluence." in signal["warnings"]


def test_signals_endpoint_returns_signal_collection() -> None:
    response = client.get("/api/v1/signals")
    payload = response.json()

    assert response.status_code == 200
    assert payload["count"] == len(payload["signals"])
    assert payload["signals"]
    assert payload["signals"][0]["direction"] in {DIRECTION_BUY, DIRECTION_SELL, DIRECTION_NEUTRAL}
    assert payload["signals"][0]["status"] in {STATUS_ACTIVE, STATUS_WATCHLIST, STATUS_NO_TRADE}
    assert isinstance(payload["signals"][0]["confidence"], int)
    assert 0 <= payload["signals"][0]["confidence"] <= 100
    for field in (
        "outcome_status",
        "scoring_breakdown",
        "quality_grade",
        "publish_eligible",
        "warnings",
        "qa_status",
        "confidence_band",
        "publish_blockers",
    ):
        assert field in payload["signals"][0]


def test_signals_endpoint_timeframe_query_limits_generation() -> None:
    response = client.get("/api/v1/signals?timeframe=1h")
    payload = response.json()

    assert response.status_code == 200
    assert payload["count"] == len(SUPPORTED_PAIRS)
    assert {signal["timeframe"] for signal in payload["signals"]} == {"1h"}


def test_signals_endpoint_pair_query_limits_generation() -> None:
    response = client.get("/api/v1/signals?pair=EURUSD")
    payload = response.json()

    assert response.status_code == 200
    assert payload["count"] == len(SUPPORTED_TIMEFRAMES)
    assert {signal["pair"] for signal in payload["signals"]} == {"EURUSD"}


def test_calibrated_mock_data_produces_actionable_and_neutral_signals() -> None:
    payload = client.get("/api/v1/signals").json()
    one_hour = [signal for signal in payload["signals"] if signal["timeframe"] == "1h"]

    assert {signal["pair"] for signal in one_hour} == set(SUPPORTED_PAIRS)
    assert any(signal["status"] in {STATUS_ACTIVE, STATUS_WATCHLIST} for signal in one_hour)
    assert any(signal["pair"] == "USDCHF" and signal["status"] == STATUS_NO_TRADE for signal in one_hour)


def test_publish_eligibility_is_reserved_for_high_quality_active_signals() -> None:
    payload = client.get("/api/v1/signals").json()
    signals = payload["signals"]

    eligible = [signal for signal in signals if signal["publish_eligible"]]
    assert eligible
    assert all(signal["status"] == STATUS_ACTIVE for signal in eligible)
    assert all(signal["confidence"] >= 80 for signal in eligible)
    assert all(signal["signal_strength"] in {"STRONG_BUY", "STRONG_SELL"} for signal in eligible)
    assert all(signal["qa_status"] == "PASS" for signal in eligible)
    assert all(not signal["severe_conflict"] for signal in eligible)


def test_conflicting_signal_gets_lower_confidence_than_aligned_signal() -> None:
    aligned = build_signal(
        pair="EURUSD",
        timeframe="1h",
        indicators={**_indicators(), "adx": 28, "rsi": 58, "stochastic_k": 64, "stochastic_d": 45},
        technical_summary={
            **_technical_summary(SUMMARY_STRONG_BUY),
            "confidence": 88,
            "scoring_breakdown": {
                "trend_score": 20,
                "moving_average_score": 22,
                "indicator_score": 18,
                "momentum_score": 12,
                "volatility_quality_score": 6,
                "combined_score": 78,
            },
        },
    )
    conflicted = build_signal(
        pair="EURUSD",
        timeframe="1h",
        indicators={**_indicators(), "adx": 30, "rsi": 55, "stochastic_k": 35, "stochastic_d": 60},
        technical_summary={
            **_technical_summary(SUMMARY_STRONG_BUY),
            "confidence": 88,
            "scoring_breakdown": {
                "trend_score": -18,
                "moving_average_score": 22,
                "indicator_score": -20,
                "momentum_score": 2,
                "volatility_quality_score": 6,
                "combined_score": 48,
            },
        },
    )

    assert conflicted["confidence"] < aligned["confidence"]
    assert conflicted["conflict_count"] > aligned["conflict_count"]
    assert conflicted["qa_status"] in {"REVIEW", "FAIL"}


def test_aligned_signal_gets_pass_and_higher_confidence() -> None:
    aligned = build_signal(
        pair="EURUSD",
        timeframe="1h",
        indicators={**_indicators(), "adx": 30, "rsi": 56, "stochastic_k": 65, "stochastic_d": 50},
        technical_summary={
            **_technical_summary(SUMMARY_STRONG_BUY),
            "confidence": 88,
            "scoring_breakdown": {
                "trend_score": 22,
                "moving_average_score": 24,
                "indicator_score": 18,
                "momentum_score": 14,
                "volatility_quality_score": 8,
                "combined_score": 86,
            },
        },
    )

    assert aligned["qa_status"] == "PASS"
    assert aligned["confidence"] >= 80
    assert aligned["publish_eligible"] is True
    assert aligned["publish_blockers"] == []


def test_severe_conflict_blocks_publishing() -> None:
    signal = build_signal(
        pair="EURUSD",
        timeframe="1h",
        indicators={**_indicators(), "adx": 32, "rsi": 52, "stochastic_k": 30, "stochastic_d": 70},
        technical_summary={
            **_technical_summary(SUMMARY_STRONG_BUY),
            "confidence": 90,
            "scoring_breakdown": {
                "trend_score": -22,
                "moving_average_score": 24,
                "indicator_score": -24,
                "momentum_score": 1,
                "volatility_quality_score": 6,
                "combined_score": 40,
            },
        },
    )

    assert signal["severe_conflict"] is True
    assert signal["publish_eligible"] is False
    assert any("Severe technical conflict" in blocker for blocker in signal["publish_blockers"])


def test_late_entry_warning_reduces_confidence_without_always_blocking() -> None:
    plain = build_signal(
        pair="EURUSD",
        timeframe="1h",
        indicators={**_indicators(), "rsi": 58},
        technical_summary={**_technical_summary(SUMMARY_BUY), "confidence": 72},
    )
    late = build_signal(
        pair="EURUSD",
        timeframe="1h",
        indicators={**_indicators(), "rsi": 74},
        technical_summary={**_technical_summary(SUMMARY_BUY), "confidence": 72},
    )

    assert late["late_entry_warning"] is True
    assert late["confidence"] < plain["confidence"]
    assert late["severe_conflict"] is False
    assert any("overbought" in warning for warning in late["warnings"])


def test_unsuitable_volatility_adds_conflict_and_blocks_publish_review() -> None:
    signal = build_signal(
        pair="EURUSD",
        timeframe="1h",
        indicators={**_indicators(), "rsi": 58},
        technical_summary={
            **_technical_summary(SUMMARY_STRONG_BUY),
            "confidence": 88,
            "scoring_breakdown": {
                "trend_score": 22,
                "moving_average_score": 24,
                "indicator_score": 18,
                "momentum_score": 14,
                "volatility_quality_score": -8,
                "combined_score": 70,
            },
        },
    )

    assert signal["conflict_count"] == 1
    assert signal["qa_status"] == "REVIEW"
    assert signal["publish_eligible"] is False
    assert any("Volatility quality" in warning for warning in signal["warnings"])
    assert any("QA status is REVIEW" in blocker for blocker in signal["publish_blockers"])


def test_publish_blockers_are_populated_when_not_publish_eligible() -> None:
    signal = build_signal(
        pair="EURUSD",
        timeframe="1h",
        indicators=_indicators(price=100.0, atr=2.0),
        technical_summary=_technical_summary(SUMMARY_BUY),
    )

    assert signal["publish_eligible"] is False
    assert signal["publish_blockers"]


def test_wide_spread_blocks_publishing(monkeypatch) -> None:
    monkeypatch.setattr(
        signal_service,
        "assess_signal_tradability",
        lambda pair, timeframe, entry: _tradability(spread_pips=7.0, spread_status="TOO_WIDE"),
    )

    signal = build_signal(
        pair="EURUSD",
        timeframe="1h",
        indicators=_indicators(price=100.0, atr=2.0),
        technical_summary=_technical_summary(SUMMARY_STRONG_BUY),
    )

    assert signal["publish_eligible"] is False
    assert "Spread is too wide for safe publishing." in signal["publish_blockers"]


def test_xauusd_spread_uses_points_and_matching_threshold(monkeypatch) -> None:
    from app.core.config import settings
    import app.services.signal_tradability_service as tradability_service

    class FakeProvider:
        latest_metadata = {
            "XAUUSD": {
                "bid": 2300.0,
                "ask": 2304.0,
                "spread": 4.0,
                "spread_points": 40.0,
                "spread_unit": "points",
                "broker_tick": True,
                "tradable": True,
                "source": "BROKER",
            }
        }

        def get_latest_price(self, pair, timeframe="1h"):
            return 2302.0

    monkeypatch.setattr(settings, "max_spread_thresholds", {**settings.max_spread_thresholds, "XAUUSD": 50.0})
    monkeypatch.setattr(tradability_service, "get_market_data_provider", lambda: FakeProvider())

    result = tradability_service.assess_signal_tradability("XAUUSD", "1h", 2302.0)

    assert result["spread_unit"] == "points"
    assert result["spread_points"] == 40.0
    assert result["xau_spread_points"] == 40.0
    assert result["spread_pips"] is None
    assert result["normalized_spread"] == 40.0
    assert result["spread_status"] == "NORMAL"
    assert result["tradable"] is True


def test_apex_indicative_only_price_returns_review_without_tradable_bid_ask(monkeypatch) -> None:
    from app.core.config import settings
    import app.services.signal_tradability_service as tradability_service

    class FakeProvider:
        latest_metadata = {
            "EURUSD": {
                "bid": None,
                "ask": None,
                "mid": 1.1000,
                "indicative_mid": 1.1000,
                "broker_tick": False,
                "tradable": False,
                "source": "BROKER_OFFLINE",
                "note": "Indicative/fallback pricing only.",
            }
        }

        def get_latest_price(self, pair, timeframe="1h"):
            return 1.1000

    monkeypatch.setattr(settings, "market_data_mode", "apex_http")
    monkeypatch.setattr(tradability_service, "get_market_data_provider", lambda: FakeProvider())

    result = tradability_service.assess_signal_tradability("EURUSD", "1h", 1.1000)

    assert result["live_mid"] == 1.1000
    assert result["live_bid"] is None
    assert result["live_ask"] is None
    assert result["tradable"] is False
    assert result["broker_tick"] is False
    assert result["spread_status"] == "UNKNOWN"
    assert result["price_reconciliation_status"] == "REVIEW"
    assert "Indicative Apex price only" in result["price_reconciliation_warning"]


def test_apex_indicative_only_price_blocks_signal_publishing(monkeypatch) -> None:
    monkeypatch.setattr(
        signal_service,
        "assess_signal_tradability",
        lambda pair, timeframe, entry: _tradability(
            live_bid=None,
            live_ask=None,
            live_mid=1.1000,
            spread_pips=None,
            spread_status="UNKNOWN",
            price_reconciliation_status="REVIEW",
            price_deviation_pips=0.0,
            price_reconciliation_warning=(
                "Indicative Apex price only; reconciliation is review-only without broker bid/ask."
            ),
            tradable=False,
            broker_tick=False,
            price_source="BROKER_OFFLINE",
        ),
    )

    signal = build_signal(
        pair="EURUSD",
        timeframe="1h",
        indicators=_indicators(price=1.1000, atr=0.001),
        technical_summary=_technical_summary(SUMMARY_STRONG_BUY),
    )

    assert signal["tradable"] is False
    assert signal["price_reconciliation_status"] == "REVIEW"
    assert signal["publish_eligible"] is False
    assert any("Indicative Apex price only" in blocker for blocker in signal["publish_blockers"])


def test_apex_broker_bid_ask_price_passes_when_spread_is_normal(monkeypatch) -> None:
    from app.core.config import settings
    import app.services.signal_tradability_service as tradability_service

    class FakeProvider:
        latest_metadata = {
            "EURUSD": {
                "bid": 1.0999,
                "ask": 1.1001,
                "mid": 1.1000,
                "spread": 0.0002,
                "spread_pips": 2.0,
                "spread_unit": "pips",
                "broker_tick": True,
                "tradable": True,
                "source": "BROKER",
            }
        }

        def get_latest_price(self, pair, timeframe="1h"):
            return 1.1000

    monkeypatch.setattr(settings, "market_data_mode", "apex_http")
    monkeypatch.setattr(settings, "max_spread_thresholds", {**settings.max_spread_thresholds, "EURUSD": 3.0})
    monkeypatch.setattr(tradability_service, "get_market_data_provider", lambda: FakeProvider())

    result = tradability_service.assess_signal_tradability("EURUSD", "1h", 1.1000)

    assert result["live_bid"] == 1.0999
    assert result["live_ask"] == 1.1001
    assert result["spread_pips"] == 2.0
    assert result["spread_unit"] == "pips"
    assert result["spread_status"] == "NORMAL"
    assert result["price_reconciliation_status"] == "PASS"
    assert result["tradable"] is True
    assert result["broker_tick"] is True


def test_apex_stale_broker_quote_preserves_bid_ask_and_reviews(monkeypatch) -> None:
    from app.core.config import settings
    import app.services.signal_tradability_service as tradability_service

    class FakeProvider:
        latest_metadata = {
            "EURUSD": {
                "bid": 1.0999,
                "ask": 1.1001,
                "mid": 1.1000,
                "spread": 0.0002,
                "spread_pips": 2.0,
                "spread_unit": "pips",
                "broker_tick": True,
                "tradable": False,
                "source": "BROKER_STALE",
                "price_source": "BROKER_STALE",
                "status": "BROKER_STALE",
                "reason": "Market is closed.",
                "quote_fresh": False,
                "market_open": False,
            }
        }

        def get_latest_price(self, pair, timeframe="1h"):
            return 1.1000

    monkeypatch.setattr(settings, "market_data_mode", "apex_http")
    monkeypatch.setattr(tradability_service, "get_market_data_provider", lambda: FakeProvider())

    result = tradability_service.assess_signal_tradability("EURUSD", "1h", 1.1000)

    assert result["live_bid"] == 1.0999
    assert result["live_ask"] == 1.1001
    assert result["broker_tick"] is True
    assert result["tradable"] is False
    assert result["price_source"] == "BROKER_STALE"
    assert result["quote_fresh"] is False
    assert result["market_open"] is False
    assert result["price_reconciliation_status"] == "REVIEW"


def test_stale_broker_quote_publish_blockers_are_not_bid_ask_unavailable(monkeypatch) -> None:
    monkeypatch.setattr(
        signal_service,
        "assess_signal_tradability",
        lambda pair, timeframe, entry: _tradability(
            live_bid=1.0999,
            live_ask=1.1001,
            live_mid=1.1000,
            spread_pips=2.0,
            spread_status="NORMAL",
            price_reconciliation_status="REVIEW",
            price_reconciliation_warning="Market is closed.",
            tradable=False,
            broker_tick=True,
            price_source="BROKER_STALE",
            quote_fresh=False,
            market_open=False,
        ),
    )

    signal = build_signal(
        pair="EURUSD",
        timeframe="1h",
        indicators=_indicators(price=1.1000, atr=0.001),
        technical_summary=_technical_summary(SUMMARY_STRONG_BUY),
    )

    assert signal["live_bid"] == 1.0999
    assert signal["live_ask"] == 1.1001
    assert signal["publish_eligible"] is False
    assert "Market is closed." in signal["publish_blockers"]
    assert "Broker quote is stale." in signal["publish_blockers"]
    assert "Broker-tradable bid/ask unavailable." not in signal["publish_blockers"]


def test_apex_xauusd_uses_normalized_spread_points(monkeypatch) -> None:
    from app.core.config import settings
    import app.services.signal_tradability_service as tradability_service

    class FakeProvider:
        latest_metadata = {
            "XAUUSD": {
                "bid": 2300.0,
                "ask": 2304.0,
                "mid": 2302.0,
                "spread": 4.0,
                "spread_points": 40.0,
                "spread_unit": "points",
                "broker_tick": True,
                "tradable": True,
                "source": "BROKER",
            }
        }

        def get_latest_price(self, pair, timeframe="1h"):
            return 2302.0

    monkeypatch.setattr(settings, "market_data_mode", "apex_http")
    monkeypatch.setattr(settings, "max_spread_thresholds", {**settings.max_spread_thresholds, "XAUUSD": 50.0})
    monkeypatch.setattr(tradability_service, "get_market_data_provider", lambda: FakeProvider())

    result = tradability_service.assess_signal_tradability("XAUUSD", "1h", 2302.0)

    assert result["spread_unit"] == "points"
    assert result["spread_points"] == 40.0
    assert result["xau_spread_points"] == 40.0
    assert result["spread_pips"] is None
    assert result["normalized_spread"] == 40.0
    assert result["spread_status"] == "NORMAL"
    assert result["tradable"] is True


def test_xauusd_spread_threshold_is_interpreted_as_points() -> None:
    import app.services.signal_tradability_service as tradability_service

    assert tradability_service.spread_unit_for_pair("XAUUSD") == "points"
    assert tradability_service.calculate_spread_points("XAUUSD", 2300.0, 2304.0) == 40.0
    assert tradability_service.classify_spread(40.0, 50.0) == "NORMAL"
    assert tradability_service.classify_spread(75.0, 50.0) == "ELEVATED"
    assert tradability_service.classify_spread(125.0, 50.0) == "TOO_WIDE"


def test_xauusd_normal_points_spread_does_not_block_publishing(monkeypatch) -> None:
    monkeypatch.setattr(
        signal_service,
        "assess_signal_tradability",
        lambda pair, timeframe, entry: _tradability(
            spread_pips=None,
            spread_points=40.0,
            xau_spread_points=40.0,
            spread_unit="points",
            normalized_spread=40.0,
            spread_status="NORMAL",
        ),
    )

    signal = build_signal(
        pair="XAUUSD",
        timeframe="1h",
        indicators=_indicators(price=2302.0, atr=2.0),
        technical_summary=_technical_summary(SUMMARY_STRONG_BUY),
    )

    assert signal["spread_unit"] == "points"
    assert signal["spread_points"] == 40.0
    assert signal["xau_spread_points"] == 40.0
    assert "Spread is too wide for safe publishing." not in signal["publish_blockers"]


def test_xauusd_wide_points_spread_blocks_publishing(monkeypatch) -> None:
    monkeypatch.setattr(
        signal_service,
        "assess_signal_tradability",
        lambda pair, timeframe, entry: _tradability(
            spread_pips=None,
            spread_points=300.0,
            xau_spread_points=300.0,
            spread_unit="points",
            normalized_spread=300.0,
            spread_status="TOO_WIDE",
        ),
    )

    signal = build_signal(
        pair="XAUUSD",
        timeframe="1h",
        indicators=_indicators(price=2302.0, atr=2.0),
        technical_summary=_technical_summary(SUMMARY_STRONG_BUY),
    )

    assert signal["spread_unit"] == "points"
    assert signal["spread_points"] == 300.0
    assert signal["xau_spread_points"] == 300.0
    assert signal["spread_pips"] is None
    assert signal["publish_eligible"] is False
    assert "Spread is too wide for safe publishing." in signal["publish_blockers"]


def test_price_deviation_fail_blocks_publishing(monkeypatch) -> None:
    monkeypatch.setattr(
        signal_service,
        "assess_signal_tradability",
        lambda pair, timeframe, entry: _tradability(
            price_reconciliation_status="FAIL",
            price_deviation_pips=25.0,
            price_reconciliation_warning="Entry is too far from live mid.",
        ),
    )

    signal = build_signal(
        pair="EURUSD",
        timeframe="1h",
        indicators=_indicators(price=100.0, atr=2.0),
        technical_summary=_technical_summary(SUMMARY_STRONG_BUY),
    )

    assert signal["publish_eligible"] is False
    assert "Signal entry is too far from live tradable price." in signal["publish_blockers"]


def test_missing_broker_tick_blocks_publishing(monkeypatch) -> None:
    monkeypatch.setattr(
        signal_service,
        "assess_signal_tradability",
        lambda pair, timeframe, entry: _tradability(
            live_bid=None,
            live_ask=None,
            spread_status="UNKNOWN",
            tradable=False,
            price_reconciliation_warning="Broker bid/ask is unavailable.",
        ),
    )

    signal = build_signal(
        pair="EURUSD",
        timeframe="1h",
        indicators=_indicators(price=100.0, atr=2.0),
        technical_summary=_technical_summary(SUMMARY_STRONG_BUY),
    )

    assert signal["publish_eligible"] is False
    assert "Broker-tradable bid/ask unavailable." in signal["publish_blockers"]


def test_signal_lookup_endpoint_returns_signal_by_id() -> None:
    signals_payload = client.get("/api/v1/signals").json()
    signal_id = signals_payload["signals"][0]["signal_id"]

    response = client.get(f"/api/v1/signals/{signal_id}")

    assert response.status_code == 200
    assert response.json()["signal_id"] == signal_id


def test_unknown_signal_lookup_returns_404() -> None:
    response = client.get("/api/v1/signals/UNKNOWN")

    assert response.status_code == 404
