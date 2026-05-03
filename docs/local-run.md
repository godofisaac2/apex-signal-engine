# Local Run

Start the Apex platform backend first on port 8001, then start this signal
engine:

```bash
cd ~/apex-signal-engine
MARKET_DATA_MODE=apex_http \
APEX_DATA_BASE_URL=http://127.0.0.1:8001 \
APEX_DATA_TIMEOUT_SECONDS=20 \
uvicorn app.main:app --reload --port 8100
```
