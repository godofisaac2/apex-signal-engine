from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router as api_router
from app.core.config import settings
from app.services.cache_service import signal_engine_cache
from app.services.market_data_service import get_supported_pairs
from app.services.scanner_service import scan_market
from app.services.technical_summary_service import get_technical_summary
import threading
import time


app = FastAPI(title=settings.app_title)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=settings.cors_allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root() -> dict[str, str]:
    return {"message": "Apex AI Signal Engine"}


app.include_router(api_router, prefix=settings.api_v1_prefix)


def _background_cache_refresh() -> None:
    time.sleep(5)
    while True:
        try:
            pairs = get_supported_pairs()[:2]
            signal_engine_cache.get_or_refresh(
                "scanner",
                f"{settings.market_data_mode}:{settings.apex_data_base_url}:1h:ANY:ANY",
                120,
                lambda: scan_market(timeframe="1h"),
                throttle_seconds=10,
            )
            for pair in pairs:
                signal_engine_cache.get_or_refresh(
                    "technical_summary",
                    f"{settings.market_data_mode}:{settings.apex_data_base_url}:{pair.upper()}:1h",
                    120,
                    lambda p=pair: get_technical_summary(pair=p, timeframe="1h"),
                    throttle_seconds=10,
                )
        except Exception:
            pass
        time.sleep(60)


@app.on_event("startup")
def start_cache_refresh() -> None:
    threading.Thread(target=_background_cache_refresh, daemon=True).start()
