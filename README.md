# Apex Signal Engine

AI signal intelligence backend for the Apex forex platform.

## Setup

Create and activate a virtual environment:

```bash
python -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Optional CORS configuration for frontend integration:

```bash
cp .env.example .env
```

Or create `.env` manually:

```text
APEX_CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
APEX_CORS_ALLOW_CREDENTIALS=false
```

If `APEX_CORS_ORIGINS` is not set, the API allows all origins with `*`.

## Run

Start the development server:

```bash
uvicorn app.main:app --reload --port 8100
```

Open the interactive API docs:

```text
http://127.0.0.1:8100/docs
```

## Endpoints

- `GET /` returns a service welcome message.
- `GET /api/v1/health` returns the service health status.
- `GET /api/v1/pairs` returns supported market pairs.
- `GET /api/v1/candles/{pair}?timeframe=1h&limit=100` returns mock OHLC candles.
- `GET /api/v1/indicators/{pair}?timeframe=1h` returns the latest technical indicator snapshot.
- `GET /api/v1/technical-summary/{pair}?timeframe=1h` returns classified technical summaries.
- `GET /api/v1/technical-summary/{pair}/multi-timeframe` returns summaries for all supported timeframes.
- `GET /api/v1/signals` returns generated mock trade signals across supported pairs and timeframes.
- `GET /api/v1/signals/{signal_id}` returns a generated signal by ID.
- `GET /api/v1/scanner?timeframe=1h&direction=BUY&min_confidence=60` returns ranked opportunities.

Supported pairs: `EURUSD`, `GBPUSD`, `USDJPY`, `USDCHF`, `XAUUSD`, `GBPJPY`.

Supported timeframes: `5m`, `15m`, `1h`, `4h`, `1d`.

Current indicators: SMA, EMA, RSI, MACD, ATR, Stochastic, ADX.

Summary values: `STRONG_BUY`, `BUY`, `NEUTRAL`, `SELL`, `STRONG_SELL`.

Signal directions: `BUY`, `SELL`, `NEUTRAL`.

Signal statuses: `ACTIVE`, `WATCHLIST`, `NO_TRADE`.

Scanner filters:

- `timeframe` defaults to `1h`.
- `direction` optionally filters to `BUY` or `SELL`.
- `min_confidence` is an optional integer percentage from `0` to `100`.

## Sample Responses

Health:

```json
{
  "status": "healthy",
  "service": "apex-ai-signal-engine"
}
```

Candles:

```json
{
  "pair": "EURUSD",
  "timeframe": "1h",
  "limit": 1,
  "supported_timeframes": ["5m", "15m", "1h", "4h", "1d"],
  "candles": [
    {
      "timestamp": "2026-01-11T09:00:00+00:00",
      "open": 1.08615,
      "high": 1.08677,
      "low": 1.08557,
      "close": 1.08619
    }
  ]
}
```

Indicators:

```json
{
  "pair": "EURUSD",
  "timeframe": "1h",
  "calculated_timestamp": "2026-01-11T09:00:00+00:00",
  "latest_close": 1.08619,
  "sma": 1.086089,
  "ema": 1.085983,
  "rsi": 79.068224,
  "macd": {
    "value": 0.000165,
    "signal": 0.000196,
    "histogram": -0.000031
  },
  "atr": 0.001202,
  "stochastic": {
    "k": 56.390977,
    "d": 54.46608
  },
  "adx": 52.978778
}
```

Technical summary:

```json
{
  "pair": "EURUSD",
  "timeframe": "1h",
  "calculated_timestamp": "2026-01-11T09:00:00+00:00",
  "latest_close": 1.08619,
  "moving_average_summary": "BUY",
  "indicator_summary": "SELL",
  "overall_summary": "NEUTRAL",
  "reasons": {
    "moving_average": ["Latest close is above SMA.", "Latest close is above EMA."],
    "indicators": ["RSI is overbought.", "MACD is below signal with negative histogram."],
    "overall": ["Combined score: 0."]
  }
}
```

Signal:

```json
{
  "signal_id": "EURUSD-1h-202601110900000000",
  "pair": "EURUSD",
  "timeframe": "1h",
  "price": 1.08619,
  "direction": "NEUTRAL",
  "signal_strength": "NEUTRAL",
  "confidence": 0.5,
  "entry": null,
  "stop_loss": null,
  "take_profit_1": null,
  "take_profit_2": null,
  "risk_reward": null,
  "reasons": ["Combined score: 0."],
  "invalidation": "No trade while technical summary remains neutral.",
  "status": "NO_TRADE"
}
```

Scanner:

```json
{
  "timeframe": "1h",
  "direction": null,
  "min_confidence": null,
  "count": 6,
  "opportunities": [
    {
      "pair": "XAUUSD",
      "direction": "NEUTRAL",
      "confidence": 0.5,
      "signal_strength": "NEUTRAL",
      "price": 2327.55,
      "risk_level": "HIGH",
      "status": "NO_TRADE"
    }
  ]
}
```

Error response:

```json
{
  "detail": "Unsupported pair 'AUDUSD'. Supported pairs: EURUSD, GBPUSD, USDJPY, USDCHF, XAUUSD, GBPJPY."
}
```

## Tests

Run the test suite:

```bash
pytest
```
