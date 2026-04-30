# Market Data Provider Setup

The Apex AI Signal Engine currently defaults to deterministic mock market data. A provider abstraction is now in place so the engine can later switch to CSV/file-backed candles or a live broker/API provider without changing the signal, scanner, technical summary, backtesting, outcome, history, Telegram, or Co-Pilot endpoints.

## Environment Variables

```env
MARKET_DATA_MODE=mock
MARKET_DATA_CSV_PATH=/absolute/path/to/candles.csv
LIVE_DATA_PROVIDER_NAME=unconfigured
LIVE_DATA_API_KEY=
LIVE_DATA_BASE_URL=
```

Do not hardcode live API keys or broker credentials in source code.

## MARKET_DATA_MODE Options

- `mock`: Default. Uses deterministic offline candle data generated inside the engine.
- `csv`: Reads candles from `MARKET_DATA_CSV_PATH`.
- `live_stub`: Placeholder for future live data integration. It does not call any external API.

If an unsupported mode is configured, the engine falls back to `mock` and reports that fallback in `/api/v1/market-data/status`.

## CSV Format

CSV mode expects these columns:

```csv
timestamp,pair,timeframe,open,high,low,close
2026-01-01T00:00:00+00:00,EURUSD,1h,1.08000,1.08300,1.07900,1.08200
```

Rules:

- `pair` should use normalized symbols such as `EURUSD`, `GBPUSD`, `USDJPY`, `USDCHF`, `XAUUSD`, `GBPJPY`.
- `timeframe` must be one of `5m`, `15m`, `1h`, `4h`, `1d`.
- `open`, `high`, `low`, and `close` must be numeric.
- The file should include enough candles for the requested pair/timeframe. Indicator-driven endpoints generally expect up to 250 candles.

## Status Endpoint

Call:

```bash
curl http://127.0.0.1:8100/api/v1/market-data/status
```

Example response:

```json
{
  "mode": "mock",
  "configured_mode": "mock",
  "provider": "MockMarketDataProvider",
  "supported_pairs": ["EURUSD", "GBPUSD", "USDJPY", "USDCHF", "XAUUSD", "GBPJPY"],
  "supported_timeframes": ["5m", "15m", "1h", "4h", "1d"],
  "live_ready": false,
  "message": "Using deterministic mock market data.",
  "validation": {
    "valid": true,
    "message": "Candle data validation passed.",
    "candle_count": 50
  }
}
```

## Data Quality Checks

The provider status includes basic candle validation:

- Required candle fields exist: `timestamp`, `open`, `high`, `low`, `close`.
- `open`, `high`, `low`, and `close` are present and numeric.
- `high >= low`.
- At least 50 candles are available for the validation sample.

CSV mode returns a clear error if the configured file is missing, unreadable, missing required columns, or fails candle validation.

## Mock Data Limitations

Mock mode is deterministic and offline. It is useful for UI development, endpoint testing, backtesting workflow validation, and repeatable QA.

It is not a live market feed. Mock candles do not include broker spread, liquidity, slippage, gaps, session effects, news shocks, rejected prices, or execution constraints. Signals generated from mock data should be treated as decision-support examples only.

## Live Provider Warning

`live_stub` is intentionally not connected to any broker or external API. If selected, candle requests return:

```text
Live market data provider is not configured yet.
```

This prevents accidental assumptions that live market data is active.

## Future Broker/API Integration Checklist

- Choose the provider: broker API, market data vendor, or internal feed.
- Add a real provider class implementing:
  - `get_candles(pair, timeframe, limit=250)`
  - `get_latest_price(pair, timeframe="1h")`
- Map provider symbols to Apex symbols, for example `EUR/USD` to `EURUSD`.
- Normalize provider timeframes to `5m`, `15m`, `1h`, `4h`, `1d`.
- Validate OHLC candle ordering, completeness, timestamps, and numeric precision.
- Handle authentication through environment variables only.
- Add timeout, retry, and rate-limit handling.
- Add clear errors for disconnected, unauthorized, throttled, or incomplete data states.
- Extend `/api/v1/market-data/status` with provider readiness details.
- Add tests for live-provider error handling and successful mocked API responses.
- Confirm downstream endpoints still work: signals, scanner, technical summary, backtesting, outcomes, history, Telegram, and Co-Pilot.
