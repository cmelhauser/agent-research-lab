# Free data sources (US-based)

Research notes (2026-10-11) for M3, the data layer. "Verified" means the research agent tested the endpoint live.

## Coinbase (#1)

### Spot BTC-USD candles

History goes back to 2015-07-20 (verified).

| | Exchange API | Advanced Trade (public) |
|---|---|---|
| Endpoint | `api.exchange.coinbase.com/products/BTC-USD/candles` | `api.coinbase.com/api/v3/brokerage/market/products/{id}/candles` |
| Granularity | 60, 300, 900, 3600, 21600, 86400 seconds | 1m, 5m, 15m, 30m, 1h, 2h, 4h, 6h, 1d |
| Max per request | 300 candles | **349 candles** (350 or more errors) |
| Time parameters | ISO dates | Unix seconds |
| Rate limit | 10 req/s | — |
| Notes | Newest first; empty buckets are omitted | Responses cached for 1s |

### Perpetual futures (Coinbase Derivatives)

- **Product:** `BIP-20DEC30-CDE` ("nano BTC Perp"). One contract is 0.01 BTC, and the price moves in $5 steps.
- **Trading hours:** 24/7, with scheduled maintenance windows.
- **Funding:** set every hour as 0.75 × premium + 0.25 × the previous rate, and paid at the twice-daily margin cycles.
- **History is short.** Candles start 2025-07-18. **There is no public endpoint for historical funding.**
  - We have to record the current funding rate (`future_product_details.funding_rate` on the products endpoint) every hour, starting as soon as possible.

### Coinbase International (INTX)

- The `BTC-PERP` funding history is public: `api-n5e1.coinbase.com/api/v1/instruments/BTC-PERP/funding` (the old host `api.international.coinbase.com` began returning 404 for every path in mid-October 2026). It goes back to about 2023-04.
- Useful as a signal only. US retail can't trade there.
- The latest row was 10 days old when checked.

### Live data and trading

- **WebSocket:** `wss://advanced-trade-ws.coinbase.com`. The `candles` channel only gives 5-minute candles. `market_trades` and `ticker` are also available.
- **Live trading auth:** CDP API keys, signing a short-lived token (JWT) with ES256. Ed25519 keys are not supported.
- **Sandbox:** `api-sandbox.coinbase.com` returns fixed mock responses for accounts and orders. It has no market data. **This confirms the plan to paper-trade with our own simulated broker.**

### ccxt

- The `coinbase` class caps candle requests at 300 and has no funding history.
- **Use direct REST calls for Coinbase.** ccxt adds little here.

## Binance (#2)

### data.binance.vision (download archive)

Base URL: `https://data.binance.vision/data/`. Every `.zip` has a matching `.zip.CHECKSUM` file containing its SHA-256.

| Dataset | Path | Starts |
|---|---|---|
| Spot candles | `spot/{daily,monthly}/klines/BTCUSDT/<tf>/` | 2017-08-17 |
| Perpetual candles | `futures/um/{daily,monthly}/klines/BTCUSDT/<tf>/` | 2020-01 |
| Funding rate | `futures/um/monthly/fundingRate/BTCUSDT/` | 2020-01 |
| Open interest and long/short ratios | `futures/um/daily/metrics/BTCUSDT/` (5-minute rows) | 2020-09-01 |
| Premium, mark and index price candles | `futures/um/{daily,monthly}/{premiumIndexKlines,markPriceKlines,indexPriceKlines}/BTCUSDT/<tf>/` | 2020-01 |

**Loader gotchas:**

- **Header rows are inconsistent.** Spot files have none. Some older futures files have none, while newer ones do. Detect the header row rather than assuming.
- **Timestamp units changed.** Spot timestamps switched from milliseconds to **microseconds from the 2025-01 files onward**. Futures files are still in milliseconds.

### Binance.US

- **Endpoint:** `api.binance.us/api/v3/klines`, up to 1000 candles per request.
- **History:** starts 2019-09.
- **Rate limit:** 6000 request weight per minute.
- Spot only.

## Macro and market-wide data

### FRED

- **Needs a free API key.** You create it yourself at fred.stlouisfed.org; it should never be committed to the repo.
- **Vintage (ALFRED) parameters:** `realtime_start`, `realtime_end`, `vintage_dates`, and `output_type` (4 returns the first-release value only).
- **Rate limit:** about 120 requests per minute.

| Series | Starts |
|---|---|
| DTWEXBGS (broad dollar index) | 2006 |
| DGS2, DGS10 (2- and 10-year Treasury yields) | 1976, 1962 |
| EFFR (effective fed funds rate) | 2000 |
| M2SL (money supply) | 1959 |
| CPIAUCSL (consumer price index) | 1947 |
| NFCI (financial conditions) | 1971 |
| VIXCLS (VIX) | 1990 |
| NASDAQCOM (Nasdaq Composite) | 1971 |
| **SP500** | **Rolling 10 years only** (from 2016-10). Use NASDAQCOM or yfinance for longer history. |

### Crypto-wide data

- **CoinGecko's free tier has no full history** for total market cap or BTC dominance. Its history endpoints are limited to 365 days, and `/global/market_cap_chart` is Pro-only.
  - **Decision:** record a `/global` snapshot every hour from now on (`lab data record`). For backtests, use a proxy: BTC market cap from CoinMetrics Community (`CapMrktCurUSD`, no key needed) ÷ (BTC + ETH + total stablecoin supply).
- **DefiLlama stablecoin supply** (no key): `stablecoins.llama.fi/stablecoincharts/all` has daily rows from 2017-11-29.
