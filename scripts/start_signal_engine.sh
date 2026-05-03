#!/usr/bin/env bash
set -euo pipefail
cd "$HOME/apex-signal-engine"
MARKET_DATA_MODE=apex_http \
APEX_DATA_BASE_URL=http://127.0.0.1:8001 \
APEX_DATA_TIMEOUT_SECONDS=20 \
uvicorn app.main:app --reload --port 8100
