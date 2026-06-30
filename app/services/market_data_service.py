from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from app.core.config import settings
from app.services.data_providers import (
    APEX_HTTP_MESSAGE,
    DEFAULT_CANDLE_LIMIT,
    LIVE_PROVIDER_NOT_CONFIGURED,
    MIN_CANDLES_PER_SERIES,
    SUPPORTED_PAIRS,
    SUPPORTED_TIMEFRAMES,
    ApexHttpMarketDataProvider,
    CsvMarketDataProvider,
    LiveHttpMarketDataProvider,
    LiveMarketDataProviderStub,
    MarketDataValidationError,
    MockMarketDataProvider,
    validate_candle_data,
)
from app.services.cache_service import candle_ttl_seconds, signal_engine_cache


ACCEPTED_MARKET_DATA_MODES = {"mock", "csv", "live_stub", "live", "apex_http"}

_TIMEFRAME_DELTAS = {
    "5m": timedelta(minutes=5),
    "15m": timedelta(minutes=15),
    "1h": timedelta(hours=1),
    "4h": timedelta(hours=4),
    "1d": timedelta(days=1),
}

_FRESHNESS_THRESHOLDS = {
    "5m": timedelta(minutes=20),
    "15m": timedelta(minutes=45),
    "1h": timedelta(hours=26),
    "4h": timedelta(hours=52),
    "1d": timedelta(hours=72),
}


def get_supported_pairs() -> list[str]:
    provider = get_market_data_provider()
    if isinstance(provider, ApexHttpMarketDataProvider):
        return provider.get_supported_pairs()
    return list(SUPPORTED_PAIRS)


def get_supported_timeframes() -> list[str]:
    return list(SUPPORTED_TIMEFRAMES)


def get_candles(
    pair: str,
    timeframe: str,
    limit: int = DEFAULT_CANDLE_LIMIT,
    mode: str | None = None,
) -> list[dict[str, str | float]]:
    provider = get_market_data_provider(mode=mode)
    key = f"{mode or _normalized_mode()}:{settings.apex_data_base_url}:{pair}:{timeframe}:{limit}"
    candles, _meta = signal_engine_cache.get_or_refresh(
        "candles",
        key,
        ttl_seconds=candle_ttl_seconds(timeframe),
        throttle_seconds=10,
        loader=lambda: provider.get_candles(pair=pair, timeframe=timeframe, limit=limit),
    )
    return candles


def get_latest_price(pair: str, timeframe: str = "1h", mode: str | None = None) -> float:
    provider = get_market_data_provider(mode=mode)
    return provider.get_latest_price(pair=pair, timeframe=timeframe)


def candle_freshness_status(
    candles: list[dict[str, str | float]],
    timeframe: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return freshness metadata for the latest candle in a timeframe series."""
    latest = candles[-1] if candles else None
    threshold = _FRESHNESS_THRESHOLDS.get(timeframe, timedelta(hours=3))
    if not latest:
        return {
            "fresh": False,
            "stale": True,
            "latest_candle_timestamp": None,
            "candle_age_seconds": None,
            "freshness_threshold_seconds": int(threshold.total_seconds()),
            "message": "No candles available for freshness validation.",
        }
    parsed = parse_candle_timestamp(str(latest.get("timestamp") or ""))
    if parsed is None:
        return {
            "fresh": False,
            "stale": True,
            "latest_candle_timestamp": latest.get("timestamp"),
            "candle_age_seconds": None,
            "freshness_threshold_seconds": int(threshold.total_seconds()),
            "message": "Latest candle timestamp is invalid.",
        }
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    age = max(0.0, (now - parsed).total_seconds())
    stale = age > threshold.total_seconds()
    return {
        "fresh": not stale,
        "stale": stale,
        "latest_candle_timestamp": parsed.isoformat(),
        "candle_age_seconds": round(age, 3),
        "freshness_threshold_seconds": int(threshold.total_seconds()),
        "message": (
            "Latest candle is fresh."
            if not stale
            else f"Latest {timeframe} candle is stale: age {int(age)}s exceeds {int(threshold.total_seconds())}s."
        ),
    }


def parse_candle_timestamp(value: str) -> datetime | None:
    if not value:
        return None
    try:
        normalized = value.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def align_to_latest_closed_candle(timeframe: str, now: datetime | None = None) -> datetime:
    """Return a current, deterministic latest candle timestamp for offline/mock mode."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)
    delta = _TIMEFRAME_DELTAS.get(timeframe, timedelta(hours=1))
    seconds = int(delta.total_seconds())
    epoch = int(now.timestamp())
    aligned = datetime.fromtimestamp(epoch - (epoch % seconds), tz=timezone.utc)
    return aligned


def get_market_data_provider(
    mode: str | None = None,
) -> MockMarketDataProvider | CsvMarketDataProvider | LiveMarketDataProviderStub | LiveHttpMarketDataProvider | ApexHttpMarketDataProvider:
    normalized_mode = _normalized_mode(mode)
    if normalized_mode == "apex_http":
        return ApexHttpMarketDataProvider(
            base_url=settings.apex_data_base_url,
            timeout_seconds=_apex_timeout_seconds(),
        )
    if normalized_mode == "csv":
        return CsvMarketDataProvider(settings.market_data_csv_path)
    if normalized_mode == "live":
        return LiveHttpMarketDataProvider(
            provider_name=settings.live_data_provider_name,
            base_url=settings.live_data_base_url,
            api_key=settings.live_data_api_key,
            auth_mode=settings.live_data_auth_mode,
        )
    if normalized_mode == "live_stub":
        return LiveMarketDataProviderStub(settings.live_data_provider_name)
    return MockMarketDataProvider()


def get_market_data_status() -> dict[str, Any]:
    configured_mode = str(settings.market_data_mode or "mock").lower()
    mode = _normalized_mode()
    provider = get_market_data_provider()
    validation = _provider_validation_status(provider)
    invalid_mode = configured_mode not in ACCEPTED_MARKET_DATA_MODES

    message = getattr(provider, "message", "")
    if invalid_mode:
        message = f"Unsupported MARKET_DATA_MODE '{configured_mode}'. Falling back to deterministic mock market data."

    configured = _provider_configured(provider)
    base_url_present = bool(getattr(settings, "live_data_base_url", None))
    api_key_present = bool(getattr(settings, "live_data_api_key", None))
    last_error = getattr(provider, "last_error", None)
    live_ready = isinstance(provider, LiveHttpMarketDataProvider) and configured and validation["valid"]
    supported_pairs = list(SUPPORTED_PAIRS)
    if isinstance(provider, ApexHttpMarketDataProvider):
        try:
            supported_pairs = provider.get_supported_pairs()
        except MarketDataValidationError:
            supported_pairs = []

    if isinstance(provider, LiveHttpMarketDataProvider) and not configured:
        message = LIVE_PROVIDER_NOT_CONFIGURED
        last_error = LIVE_PROVIDER_NOT_CONFIGURED
    if isinstance(provider, ApexHttpMarketDataProvider):
        message = APEX_HTTP_MESSAGE if validation["valid"] else validation["message"]
        last_error = None if validation["valid"] else validation["message"]
        live_ready = validation["valid"]

    return {
        "mode": mode,
        "configured_mode": configured_mode,
        "provider": provider.__class__.__name__,
        "supported_pairs": supported_pairs,
        "supported_timeframes": get_supported_timeframes(),
        "live_ready": live_ready,
        "apex_base_url": settings.apex_data_base_url if isinstance(provider, ApexHttpMarketDataProvider) else None,
        "apex_timeout_seconds": provider.timeout_seconds if isinstance(provider, ApexHttpMarketDataProvider) else None,
        "configured": configured,
        "base_url_present": base_url_present,
        "api_key_present": api_key_present,
        "message": message,
        "last_error": last_error,
        "validation": validation,
    }


def get_deep_health_status() -> dict[str, Any]:
    market_status = get_market_data_status()
    mode = market_status.get("mode")
    env_issues = []
    if mode == "apex_http":
        if not settings.apex_data_base_url:
            env_issues.append("APEX_DATA_BASE_URL is required when MARKET_DATA_MODE=apex_http.")

    apex_connectivity = None
    if mode == "apex_http":
        apex_connectivity = bool(market_status.get("supported_pairs")) and not bool(market_status.get("last_error"))

    apex_timeout_seconds = market_status.get("apex_timeout_seconds")
    last_error = market_status.get("last_error")
    return {
        "status": "healthy" if market_status.get("live_ready") or mode in {"mock", "csv"} else "degraded",
        "service": "apex-ai-signal-engine",
        "market_data_mode": mode,
        "configured_market_data_mode": market_status.get("configured_mode"),
        "provider": market_status.get("provider"),
        "apex_base_url": _safe_base_url(settings.apex_data_base_url) if mode == "apex_http" else None,
        "apex_timeout_seconds": apex_timeout_seconds,
        "apex_connectivity": apex_connectivity,
        "live_ready": bool(market_status.get("live_ready")),
        "supported_pairs": market_status.get("supported_pairs", []),
        "supported_timeframes": market_status.get("supported_timeframes", []),
        "last_error": last_error,
        "warnings": env_issues,
        "validation": market_status.get("validation"),
        "env_valid": not env_issues,
        "env_issues": env_issues,
        "timeout_seconds": apex_timeout_seconds,
        "last_provider_error": last_error,
    }


def _safe_base_url(value: str | None) -> str | None:
    if not value:
        return value
    try:
        parsed = urlsplit(value)
        host = parsed.hostname or ""
        if parsed.port:
            host = f"{host}:{parsed.port}"
        return urlunsplit((parsed.scheme, host, parsed.path.rstrip("/"), "", ""))
    except ValueError:
        return ""


def _normalized_mode(mode: str | None = None) -> str:
    configured_mode = str(mode or settings.market_data_mode or "mock").lower()
    if configured_mode not in ACCEPTED_MARKET_DATA_MODES:
        return "mock"
    return configured_mode


def _apex_timeout_seconds() -> float:
    value = os.getenv("APEX_DATA_TIMEOUT_SECONDS")
    if value not in (None, ""):
        try:
            return float(value)
        except (TypeError, ValueError):
            return settings.apex_data_timeout_seconds
    return settings.apex_data_timeout_seconds


def _provider_configured(
    provider: MockMarketDataProvider | CsvMarketDataProvider | LiveMarketDataProviderStub | LiveHttpMarketDataProvider | ApexHttpMarketDataProvider,
) -> bool:
    if isinstance(provider, ApexHttpMarketDataProvider):
        return bool(provider.base_url)
    if isinstance(provider, LiveHttpMarketDataProvider):
        return provider.configured
    if isinstance(provider, LiveMarketDataProviderStub):
        return False
    if isinstance(provider, CsvMarketDataProvider):
        return bool(provider.csv_path)
    return True


def _provider_validation_status(
    provider: MockMarketDataProvider | CsvMarketDataProvider | LiveMarketDataProviderStub | LiveHttpMarketDataProvider | ApexHttpMarketDataProvider,
) -> dict[str, Any]:
    if isinstance(provider, LiveMarketDataProviderStub):
        return {"valid": False, "message": provider.message, "candle_count": 0}
    if isinstance(provider, LiveHttpMarketDataProvider):
        if not provider.configured:
            return {"valid": False, "message": LIVE_PROVIDER_NOT_CONFIGURED, "candle_count": 0}
        return {
            "valid": True,
            "message": "Live provider configured; candle validation runs on fetch.",
            "candle_count": 0,
        }
    if isinstance(provider, ApexHttpMarketDataProvider):
        try:
            pairs = provider.get_supported_pairs()
            return {
                "valid": True,
                "message": f"{APEX_HTTP_MESSAGE} Candle validation is deferred until signal generation.",
                "candle_count": 0,
                "supported_pair_count": len(pairs),
                "usable_pairs": pairs,
                "unavailable_pairs": [],
            }
        except MarketDataValidationError as exc:
            return {"valid": False, "message": str(exc), "candle_count": 0, "supported_pair_count": 0, "usable_pairs": [], "unavailable_pairs": []}
    try:
        candles = provider.get_candles(pair=SUPPORTED_PAIRS[0], timeframe="1h", limit=50)
        return validate_candle_data(candles, minimum=50)
    except MarketDataValidationError as exc:
        return {"valid": False, "message": str(exc), "candle_count": 0}
