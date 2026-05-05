from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable


TIMEFRAME_TTLS = {"5m": 60, "15m": 180, "1h": 300, "4h": 900, "1d": 3600}
ENDPOINT_TTLS = {"scanner": 120, "technical_summary": 120, "signals": 60}


@dataclass
class CacheEntry:
    value: Any
    created_at: float
    ttl_seconds: float
    last_refreshed_at: str

    @property
    def age_seconds(self) -> float:
        return max(0.0, time.time() - self.created_at)

    @property
    def stale(self) -> bool:
        return self.age_seconds > self.ttl_seconds


class SignalEngineCache:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._entries: dict[tuple[str, str], CacheEntry] = {}
        self._throttle_until: dict[tuple[str, str], float] = {}
        self._backoff_until: dict[tuple[str, str], float] = {}
        self.stats = {"hits": 0, "misses": 0, "stale_returns": 0, "refreshes": 0, "throttled": 0, "backoffs": 0}

    def get_or_refresh(
        self,
        namespace: str,
        key: str,
        ttl_seconds: float,
        loader: Callable[[], Any],
        throttle_seconds: float = 5.0,
    ) -> tuple[Any, dict[str, Any]]:
        entry = self._get_entry(namespace, key)
        if entry and not entry.stale:
            self.stats["hits"] += 1
            return entry.value, self._meta(entry, "hit")
        if entry:
            self.stats["stale_returns"] += 1
        else:
            self.stats["misses"] += 1

        cache_key = (namespace, key)
        now = time.time()
        with self._lock:
            backoff = self._backoff_until.get(cache_key, 0)
            if entry and backoff > now:
                self.stats["backoffs"] += 1
                meta = self._meta(entry, "stale")
                meta["warning"] = "Serving cached data during upstream rate-limit backoff."
                return entry.value, meta
            throttle = self._throttle_until.get(cache_key, 0)
            if entry and throttle > now:
                self.stats["throttled"] += 1
                meta = self._meta(entry, "stale")
                meta["warning"] = "Refresh throttled; serving cached data."
                return entry.value, meta
            self._throttle_until[cache_key] = now + throttle_seconds

        try:
            value = loader()
            new_entry = CacheEntry(value=value, created_at=time.time(), ttl_seconds=ttl_seconds, last_refreshed_at=datetime.now(timezone.utc).isoformat())
            with self._lock:
                self._entries[cache_key] = new_entry
                self.stats["refreshes"] += 1
            return value, self._meta(new_entry, "refresh")
        except Exception as exc:
            if _is_rate_limited(exc):
                with self._lock:
                    self._backoff_until[cache_key] = time.time() + 120
            if entry:
                meta = self._meta(entry, "stale")
                meta["warning"] = f"Live computation failed; serving cached data: {exc}"
                return entry.value, meta
            raise
        finally:
            with self._lock:
                self._throttle_until.pop(cache_key, None)

    def diagnostics(self) -> dict[str, Any]:
        with self._lock:
            return {
                "stats": dict(self.stats),
                "entries": {f"{ns}:{key}": self._meta(entry, "hit" if not entry.stale else "stale") for (ns, key), entry in self._entries.items()},
            }

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._throttle_until.clear()
            self._backoff_until.clear()

    def _get_entry(self, namespace: str, key: str) -> CacheEntry | None:
        with self._lock:
            return self._entries.get((namespace, key))

    def _meta(self, entry: CacheEntry, status: str) -> dict[str, Any]:
        return {
            "source": "cache" if status in {"hit", "stale"} else "live",
            "cache_status": status,
            "cache_age_seconds": round(entry.age_seconds, 3),
            "last_refreshed_at": entry.last_refreshed_at,
            "stale": entry.stale,
            "ttl_seconds": entry.ttl_seconds,
        }


def candle_ttl_seconds(timeframe: str) -> int:
    return TIMEFRAME_TTLS.get(str(timeframe or "").lower(), 300)


def with_cache_metadata(payload: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
    out = dict(payload)
    out.update({
        "source": "cache" if meta.get("source") == "cache" else out.get("source", "live"),
        "cache_age_seconds": meta.get("cache_age_seconds"),
        "last_refreshed_at": meta.get("last_refreshed_at"),
        "stale": bool(meta.get("stale", False)),
        "cache_status": meta.get("cache_status"),
    })
    if meta.get("warning"):
        out["warning"] = meta["warning"]
    return out


def _is_rate_limited(exc: Exception) -> bool:
    text = str(exc).lower()
    return "429" in text or "too many requests" in text or "rate limit" in text


signal_engine_cache = SignalEngineCache()
