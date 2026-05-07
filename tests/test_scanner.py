from typing import Optional

from fastapi.testclient import TestClient

from app.main import app
from app.services.scanner_service import scan_market
from app.services.signal_service import DIRECTION_BUY, DIRECTION_NEUTRAL, DIRECTION_SELL


client = TestClient(app)


def _signal(
    pair: str,
    direction: str,
    confidence: int,
    signal_strength: str = "BUY",
    status: str = "WATCHLIST",
    risk_reward: Optional[float] = 2.0,
    publish_eligible: bool = False,
    quality_grade: Optional[str] = None,
) -> dict:
    return {
        "pair": pair,
        "direction": direction,
        "confidence": confidence,
        "signal_strength": signal_strength,
        "price": 100.0,
        "risk_reward": risk_reward,
        "status": status,
        "confidence_band": "HIGH_CONVICTION" if confidence >= 80 else "MODERATE",
        "qa_status": "PASS",
        "publish_eligible": publish_eligible,
        "publish_blockers": [] if publish_eligible else ["Only ACTIVE signals can be published."],
        "conflict_count": 0,
        "severe_conflict": False,
        "late_entry_warning": False,
        "spread_status": "NORMAL",
        "spread_pips": 1.0,
        "spread_points": None,
        "xau_spread_points": None,
        "spread_unit": "pips",
        "normalized_spread": 1.0,
        "price_reconciliation_status": "PASS",
        "tradable": True,
        "price_source": "BROKER",
        "broker_tick": True,
        "quality_grade": quality_grade or ("A" if confidence >= 80 else "C"),
    }


def test_scanner_ranks_opportunities_by_confidence() -> None:
    result = scan_market(
        signals=[
            _signal("EURUSD", DIRECTION_BUY, 65),
            _signal("GBPUSD", DIRECTION_SELL, 85),
            _signal("USDJPY", DIRECTION_NEUTRAL, 50, signal_strength="NEUTRAL", status="NO_TRADE"),
        ]
    )

    assert [item["pair"] for item in result["opportunities"]] == ["GBPUSD", "EURUSD"]
    assert result["opportunities"][0]["risk_level"] == "LOW"


def test_scanner_filters_by_direction() -> None:
    result = scan_market(
        direction=DIRECTION_BUY,
        signals=[
            _signal("EURUSD", DIRECTION_BUY, 65),
            _signal("GBPUSD", DIRECTION_SELL, 85),
        ],
    )

    assert result["count"] == 1
    assert result["opportunities"][0]["direction"] == DIRECTION_BUY


def test_scanner_filters_by_min_confidence_percentage() -> None:
    result = scan_market(
        min_confidence=70,
        signals=[
            _signal("EURUSD", DIRECTION_BUY, 65),
            _signal("GBPUSD", DIRECTION_SELL, 85),
        ],
    )

    assert result["count"] == 1
    assert result["opportunities"][0]["pair"] == "GBPUSD"


def test_scanner_endpoint_returns_ranked_opportunities() -> None:
    response = client.get("/api/v1/scanner?timeframe=1h")
    payload = response.json()

    assert response.status_code == 200
    assert payload["timeframe"] == "1h"
    assert payload["count"] == len(payload["opportunities"])

    item = payload["opportunities"][0]
    assert set(item.keys()) == {
        "pair",
        "timeframe_role",
        "primary_setup_timeframe",
        "bias_timeframe",
        "entry_confirmation_timeframe",
        "direction",
        "confidence",
        "signal_strength",
        "price",
        "entry",
        "stop_loss",
        "take_profit_1",
        "take_profit_2",
        "risk_reward",
        "risk_reward_tp1",
        "risk_reward_tp2",
        "risk_reward_target",
        "risk_level",
        "status",
        "confidence_band",
        "qa_status",
        "publish_eligible",
        "publish_blockers",
        "conflict_count",
        "severe_conflict",
        "late_entry_warning",
        "spread_status",
        "spread_pips",
        "spread_points",
        "xau_spread_points",
        "spread_unit",
        "normalized_spread",
        "price_reconciliation_status",
        "tradable",
        "price_source",
        "broker_tick",
        "quote_fresh",
        "market_open",
        "quote_status",
        "generated_at",
        "candle_timestamp",
        "candle_age_seconds",
        "stale_analysis",
        "data_status",
        "quality_grade",
        "data_available",
        "final_decision",
        "mtf_confirmation",
        "timeframe_roles",
        "decision_source",
        "decision_cache_age_seconds",
    }
    assert item["qa_status"] in {"PASS", "REVIEW", "FAIL"}
    assert item["confidence_band"] in {"INSTITUTIONAL_GRADE", "HIGH_CONVICTION", "MODERATE", "LOW", "AVOID"}
    assert isinstance(item["publish_blockers"], list)
    assert isinstance(item["conflict_count"], int)
    assert isinstance(item["severe_conflict"], bool)
    assert isinstance(item["late_entry_warning"], bool)
    assert item["spread_status"] in {"NORMAL", "ELEVATED", "TOO_WIDE", "UNKNOWN"}
    assert "price_reconciliation_status" in item
    assert isinstance(item["tradable"], bool)
    assert isinstance(item["broker_tick"], bool)


def test_scanner_endpoint_applies_filters() -> None:
    response = client.get("/api/v1/scanner?timeframe=1h&direction=BUY&min_confidence=60")
    payload = response.json()

    assert response.status_code == 200
    assert all(item["direction"] == DIRECTION_BUY for item in payload["opportunities"])
    assert all(item["confidence"] >= 60 for item in payload["opportunities"])


def test_scanner_endpoint_returns_integer_confidence_and_ranked_results() -> None:
    response = client.get("/api/v1/scanner?timeframe=1h&min_confidence=50")
    payload = response.json()

    assert response.status_code == 200
    assert payload["opportunities"]
    rank_tuples = [
        (bool(item["publish_eligible"]), item["confidence"], {"A+": 5, "A": 4, "B": 3, "C": 2, "D": 1}.get(item["quality_grade"], 0))
        for item in payload["opportunities"]
    ]
    assert rank_tuples == sorted(rank_tuples, reverse=True)
    confidences = [item["confidence"] for item in payload["opportunities"]]
    assert all(isinstance(confidence, int) for confidence in confidences)
    assert all(0 <= confidence <= 100 for confidence in confidences)
    assert any(item["status"] in {"ACTIVE", "WATCHLIST"} for item in payload["opportunities"])
    assert all(
        "qa_status" in item
        and "confidence_band" in item
        and "publish_blockers" in item
        and "conflict_count" in item
        for item in payload["opportunities"]
    )


def test_scanner_preserves_xauusd_spread_point_fields() -> None:
    result = scan_market(
        signals=[
            {
                **_signal("XAUUSD", DIRECTION_BUY, 84, status="ACTIVE", publish_eligible=True, quality_grade="A"),
                "spread_pips": None,
                "spread_points": 40.0,
                "xau_spread_points": 40.0,
                "spread_unit": "points",
                "normalized_spread": 40.0,
            }
        ]
    )

    item = result["opportunities"][0]
    assert item["pair"] == "XAUUSD"
    assert item["spread_pips"] is None
    assert item["spread_points"] == 40.0
    assert item["xau_spread_points"] == 40.0
    assert item["spread_unit"] == "points"
    assert item["normalized_spread"] == 40.0


def test_scanner_ranks_publishable_signals_first() -> None:
    result = scan_market(
        signals=[
            _signal("EURUSD", DIRECTION_BUY, 92, status="ACTIVE", publish_eligible=False, quality_grade="A+"),
            _signal("GBPUSD", DIRECTION_SELL, 82, status="ACTIVE", publish_eligible=True, quality_grade="A"),
        ]
    )

    assert [item["pair"] for item in result["opportunities"]] == ["GBPUSD", "EURUSD"]


def test_scanner_rejects_invalid_direction() -> None:
    response = client.get("/api/v1/scanner?direction=NEUTRAL")

    assert response.status_code == 400
    assert "Unsupported scanner direction" in response.json()["detail"]
