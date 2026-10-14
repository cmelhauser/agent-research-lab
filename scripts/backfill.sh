#!/usr/bin/env bash
# One-time (and safely repeatable) historical backfill of every free source into
# data/. Re-running only adds missing rows. Binance monthly archives exist only
# for completed months, so --to defaults to last month. Takes a while (thousands
# of daily open-interest files); run it in the background.
#   scripts/backfill.sh            # everything
#   FRED_API_KEY=... scripts/backfill.sh   # also macro series
set -uo pipefail
cd "$(dirname "$0")/.."
LAST_MONTH="$(date -u -v-1m +%Y-%m 2>/dev/null || date -u -d 'last month' +%Y-%m)"
# Daily archives appear a day or more after the day ends; stop two days back.
LAST_DAY="$(date -u -v-2d +%Y-%m-%d 2>/dev/null || date -u -d '2 days ago' +%Y-%m-%d)"
failed=0
run() { echo "== lab data $*"; .venv/bin/lab data "$@" || { failed=$((failed + 1)); echo "!! failed: $*"; }; }

run coinbase-candles BTC-USD --granularity 3600 --start 2015-07-20
run coinbase-candles BTC-USD --granularity 86400 --start 2015-07-20
run coinbase-intx-funding
run binance-klines BTCUSDT --market spot --interval 1h --from 2017-08 --to "$LAST_MONTH"
run binance-klines ETHUSDT --market spot --interval 1h --from 2017-08 --to "$LAST_MONTH"
run binance-klines BTCUSDT --market spot --interval 15m --from 2017-08 --to "$LAST_MONTH"
run binance-klines BTCUSDT --market spot --interval 5m --from 2017-08 --to "$LAST_MONTH"
run binance-klines BTCUSDT --market um --interval 1h --from 2020-01 --to "$LAST_MONTH"
run binance-funding BTCUSDT --from 2020-01 --to "$LAST_MONTH"
run binance-metrics BTCUSDT --from 2020-09-01 --to "$LAST_DAY"
run defillama-stablecoins
run coinmetrics-mcap --assets btc,eth --start 2015-01-01
run coinmetrics-onchain --start 2015-01-01
if [[ -n "${FRED_API_KEY:-}" ]]; then run fred; else echo "== skipping FRED (set FRED_API_KEY)"; fi
run status >/dev/null
echo "backfill finished with $failed failed step(s)"
exit $((failed > 0))
