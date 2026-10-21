#!/usr/bin/env bash
# One-time (and safely repeatable) historical backfill into data/ of every
# source that has free history: Coinbase BTC-USD and ETH-USD candles and
# International funding, the Binance archive (BTC, ETH, XRP and SOL spot, BTC, XRP and SOL perp
# candles, funding and metrics), DefiLlama stablecoin and USDC supply,
# CoinMetrics market caps and on-chain metrics, Yahoo daily bars for the ETF,
# STRC and XRP symbols, and FRED (only with a key). The Coinbase perp funding
# and CoinGecko snapshots have no history and come from the hourly recorder
# (scripts/install-recorder.sh). Re-running only adds missing rows. Binance
# monthly archives exist only for completed months, so --to defaults to last
# month. Takes a while (thousands of daily open-interest files); run it in the
# background.
#   scripts/backfill.sh            # everything but FRED
#   FRED_API_KEY=... scripts/backfill.sh   # also macro series (the key is never printed)
set -uo pipefail
cd "$(dirname "$0")/.."
LAST_MONTH="$(date -u -v-1m +%Y-%m 2>/dev/null || date -u -d "$(date -u +%Y-%m-01) -1 month" +%Y-%m)"
# Daily archives appear a day or more after the day ends; stop two days back.
LAST_DAY="$(date -u -v-2d +%Y-%m-%d 2>/dev/null || date -u -d '2 days ago' +%Y-%m-%d)"
failed=0
run() { echo "== lab data $*"; .venv/bin/lab data "$@" || { failed=$((failed + 1)); echo "!! failed: $*"; }; }

run coinbase-candles BTC-USD --granularity 3600 --start 2015-07-20
run coinbase-candles BTC-USD --granularity 86400 --start 2015-07-20
run coinbase-candles ETH-USD --granularity 86400 --start 2015-07-20
run coinbase-intx-funding
run binance-klines BTCUSDT --market spot --interval 1h --from 2017-08 --to "$LAST_MONTH"
run binance-klines ETHUSDT --market spot --interval 1h --from 2017-08 --to "$LAST_MONTH"
run binance-klines BTCUSDT --market spot --interval 15m --from 2017-08 --to "$LAST_MONTH"
run binance-klines BTCUSDT --market spot --interval 5m --from 2017-08 --to "$LAST_MONTH"
run binance-klines XRPUSDT --market spot --interval 1d --from 2018-05 --to "$LAST_MONTH"
run binance-klines SOLUSDT --market spot --interval 1d --from 2020-08 --to "$LAST_MONTH"
run binance-klines XRPUSDT --market spot --interval 1h --from 2018-05 --to "$LAST_MONTH"
run binance-klines SOLUSDT --market spot --interval 1h --from 2020-08 --to "$LAST_MONTH"
run binance-klines XRPUSDT --market um --interval 1h --from 2020-01 --to "$LAST_MONTH"
run binance-klines SOLUSDT --market um --interval 1h --from 2020-09 --to "$LAST_MONTH"
run binance-funding XRPUSDT --from 2020-01 --to "$LAST_MONTH"
run binance-funding SOLUSDT --from 2020-09 --to "$LAST_MONTH"
run coinbase-candles SOL-USD --granularity 86400 --start 2021-06-01
run binance-klines BTCUSDT --market um --interval 1h --from 2020-01 --to "$LAST_MONTH"
run binance-funding BTCUSDT --from 2020-01 --to "$LAST_MONTH"
run binance-metrics BTCUSDT --from 2020-09-01 --to "$LAST_DAY"
run defillama-stablecoins
run defillama-usdc
run coinmetrics-mcap --assets btc,eth --start 2015-01-01
run coinmetrics-onchain --start 2015-01-01
# ETF sleeves, the ETF forward test, STRC and XRP (Yahoo's unofficial chart endpoint).
for symbol in BIL GLD IEF SPY PDBC DBMF GBTC IBIT ETHA STRC XRP-USD QQQ IWM EFA EEM TLT LQD VNQ DBC; do
  run yahoo-daily "$symbol"
done
# The default FRED series, then the two extra ones the ensemble-three agents use.
if [[ -n "${FRED_API_KEY:-}" ]]; then run fred; run fred DFII10 WALCL; else echo "== skipping FRED (set FRED_API_KEY)"; fi
run status >/dev/null
echo "backfill finished with $failed failed step(s)"
exit $((failed > 0))
