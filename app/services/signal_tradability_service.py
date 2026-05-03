from __future__ import annotations

from typing import Any

from app.core.config import settings
from app.services.data_providers import ApexHttpMarketDataProvider, MarketDataValidationError
from app.services.data_providers.base import normalize_pair
from app.services.market_data_service import get_market_data_provider
from app.services.price_reconciliation_service import calculate_deviation_pips


SPREAD_NORMAL = "NORMAL"
SPREAD_ELEVATED = "ELEVATED"
SPREAD_TOO_WIDE = "TOO_WIDE"
SPREAD_UNKNOWN = "UNKNOWN"

RECONCILIATION_PASS = "PASS"
RECONCILIATION_REVIEW = "REVIEW"
RECONCILIATION_FAIL = "FAIL"
RECONCILIATION_UNKNOWN = "UNKNOWN"


def assess_signal_tradability(pair: str, timeframe: str, entry: float | None) -> dict[str, Any]:
    normalized_pair = normalize_pair(pair)
    threshold = max_spread_threshold(normalized_pair)
    mode = str(settings.market_data_mode or "mock").lower()
    try:
        provider = get_market_data_provider()
        live_mid = provider.get_latest_price(normalized_pair, timeframe=timeframe)
        metadata = dict(getattr(provider, "latest_metadata", {}).get(normalized_pair, {}))
    except (MarketDataValidationError, Exception) as exc:
        return _unknown_result(
            pair=normalized_pair,
            warning=f"Live tradable price unavailable: {exc}",
            tradable=False,
        )

    live_bid = _float_or_none(metadata.get("bid"))
    live_ask = _float_or_none(metadata.get("ask"))
    spread = _float_or_none(metadata.get("spread"))
    spread_pips = _float_or_none(metadata.get("spread_pips"))
    broker_tick = metadata.get("broker_tick")
    source_tradable = metadata.get("tradable")
    spread_unit = spread_unit_for_pair(normalized_pair)
    spread_points = None
    xau_spread_points = None
    normalized_spread = None

    if live_bid is None or live_ask is None:
        if isinstance(provider, ApexHttpMarketDataProvider) or mode == "apex_http":
            spread_status = SPREAD_UNKNOWN
            tradable = False
            warning = "Broker bid/ask is unavailable from Apex live pricing."
        else:
            live_bid = live_ask = float(live_mid)
            spread = 0.0
            spread_pips = 0.0 if spread_unit == "pips" else None
            spread_points = 0.0 if spread_unit == "points" else None
            xau_spread_points = spread_points if spread_unit == "points" and "XAU" in normalized_pair else None
            normalized_spread = 0.0
            spread_status = SPREAD_NORMAL
            tradable = True
            warning = None
    else:
        if spread is None:
            spread = abs(live_ask - live_bid)
        if spread_unit == "points":
            spread_points = calculate_spread_points(normalized_pair, live_bid, live_ask)
            xau_spread_points = spread_points if "XAU" in normalized_pair else None
            normalized_spread = spread_points
            spread_pips = None
        elif spread_pips is None:
            spread_pips = calculate_deviation_pips(normalized_pair, live_bid, live_ask)
            normalized_spread = spread_pips
        else:
            normalized_spread = spread_pips
        spread_status = classify_spread(normalized_spread, threshold)
        tradable = bool(source_tradable) and broker_tick is not False
        warning = None
        if not tradable:
            warning = "Apex live price is not marked tradable by the broker data path."

    reconciliation = reconcile_entry_to_live_mid(normalized_pair, entry, live_mid)
    if reconciliation["status"] != RECONCILIATION_PASS:
        warning = reconciliation["warning"] if warning is None else f"{warning} {reconciliation['warning']}"

    return {
        "live_bid": live_bid,
        "live_ask": live_ask,
        "live_mid": float(live_mid),
        "spread": spread,
        "spread_pips": spread_pips,
        "spread_points": spread_points,
        "xau_spread_points": xau_spread_points,
        "spread_unit": spread_unit,
        "normalized_spread": normalized_spread,
        "spread_status": spread_status,
        "price_reconciliation_status": reconciliation["status"],
        "price_deviation_pips": reconciliation["deviation_pips"],
        "price_reconciliation_warning": warning,
        "tradable": tradable,
    }


def max_spread_threshold(pair: str) -> float:
    normalized_pair = normalize_pair(pair)
    thresholds = getattr(settings, "max_spread_thresholds", {}) or {}
    return float(thresholds.get(normalized_pair, 3.0))


def spread_unit_for_pair(pair: str) -> str:
    return "points" if "XAU" in normalize_pair(pair) else "pips"


def calculate_spread_points(pair: str, bid: float, ask: float) -> float:
    normalized_pair = normalize_pair(pair)
    point_size = 0.1 if "XAU" in normalized_pair else 0.01 if normalized_pair.endswith("JPY") else 0.0001
    return round(abs(float(ask) - float(bid)) / point_size, 2)


def classify_spread(normalized_spread: float | None, threshold: float) -> str:
    if normalized_spread is None:
        return SPREAD_UNKNOWN
    if normalized_spread <= threshold:
        return SPREAD_NORMAL
    if normalized_spread <= threshold * 2:
        return SPREAD_ELEVATED
    return SPREAD_TOO_WIDE


def reconcile_entry_to_live_mid(pair: str, entry: float | None, live_mid: float | None) -> dict[str, Any]:
    if entry is None or live_mid is None:
        return {
            "status": RECONCILIATION_UNKNOWN,
            "deviation_pips": None,
            "warning": "Entry/live price reconciliation unavailable.",
        }
    allowed = float(settings.max_price_deviation_pips)
    deviation_pips = calculate_deviation_pips(pair, entry, live_mid)
    if deviation_pips <= allowed:
        return {"status": RECONCILIATION_PASS, "deviation_pips": deviation_pips, "warning": None}
    if deviation_pips <= allowed * 2:
        return {
            "status": RECONCILIATION_REVIEW,
            "deviation_pips": deviation_pips,
            "warning": f"Entry is {deviation_pips:g} pips from live mid; review before publishing.",
        }
    return {
        "status": RECONCILIATION_FAIL,
        "deviation_pips": deviation_pips,
        "warning": f"Entry is {deviation_pips:g} pips from live mid; publishing is blocked.",
    }


def _unknown_result(pair: str, warning: str, tradable: bool) -> dict[str, Any]:
    return {
        "live_bid": None,
        "live_ask": None,
        "live_mid": None,
        "spread": None,
        "spread_pips": None,
        "spread_points": None,
        "xau_spread_points": None,
        "spread_unit": spread_unit_for_pair(pair),
        "normalized_spread": None,
        "spread_status": SPREAD_UNKNOWN,
        "price_reconciliation_status": RECONCILIATION_UNKNOWN,
        "price_deviation_pips": None,
        "price_reconciliation_warning": warning,
        "tradable": tradable,
    }


def _float_or_none(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None
