from __future__ import annotations

from typing import Any

from app.core.config import settings
from app.services.market_data_service import get_latest_price


STATUS_OK = "OK"
STATUS_WARNING = "WARNING"
STATUS_BLOCK_SIGNAL = "BLOCK_SIGNAL"


def get_pip_size(pair: str) -> float:
    normalized_pair = pair.upper()
    if "XAU" in normalized_pair:
        return 0.1
    if normalized_pair.endswith("JPY"):
        return 0.01
    return 0.0001


def calculate_deviation_pips(pair: str, primary_price: float, reference_price: float) -> float:
    pip_size = get_pip_size(pair)
    return round(abs(float(primary_price) - float(reference_price)) / pip_size, 2)


def deviation_status(deviation_pips: float, max_allowed_pips: float) -> str:
    if deviation_pips <= max_allowed_pips:
        return STATUS_OK
    if deviation_pips <= max_allowed_pips * 2:
        return STATUS_WARNING
    return STATUS_BLOCK_SIGNAL


def reconcile_prices(
    pair: str,
    timeframe: str,
    primary_price: float,
    reference_price: float,
    max_allowed_pips: float | None = None,
) -> dict[str, Any]:
    allowed_pips = float(max_allowed_pips if max_allowed_pips is not None else settings.max_price_deviation_pips)
    deviation = round(abs(float(primary_price) - float(reference_price)), 6)
    deviation_pips = calculate_deviation_pips(pair, primary_price, reference_price)
    status = deviation_status(deviation_pips, allowed_pips)

    return {
        "pair": pair.upper(),
        "timeframe": timeframe,
        "primary_price": float(primary_price),
        "reference_price": float(reference_price),
        "deviation": deviation,
        "deviation_pips": deviation_pips,
        "max_allowed_pips": allowed_pips,
        "status": status,
        "message": _message(status, deviation_pips, allowed_pips),
    }


def reconcile_latest_price(pair: str, timeframe: str = "1h") -> dict[str, Any]:
    normalized_pair = pair.upper()
    primary_price = get_latest_price(normalized_pair, timeframe=timeframe)
    reference_price = get_latest_price(
        normalized_pair,
        timeframe=timeframe,
        mode=settings.reference_data_mode,
    )
    return reconcile_prices(
        pair=normalized_pair,
        timeframe=timeframe,
        primary_price=primary_price,
        reference_price=reference_price,
        max_allowed_pips=settings.max_price_deviation_pips,
    )


def _message(status: str, deviation_pips: float, max_allowed_pips: float) -> str:
    if status == STATUS_OK:
        return f"Primary and reference prices are within {max_allowed_pips:g} pips."
    if status == STATUS_WARNING:
        return (
            f"Price deviation is {deviation_pips:g} pips, above the {max_allowed_pips:g} pip tolerance. "
            "Review source differences before acting."
        )
    return (
        f"Price deviation is {deviation_pips:g} pips, materially above the {max_allowed_pips:g} pip tolerance. "
        "Signal blocking is recommended when enforcement is enabled."
    )
