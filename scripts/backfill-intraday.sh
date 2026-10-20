#!/usr/bin/env bash
# Backfill the intraday series not covered by scripts/backfill.sh, as far back as each source goes
# (5-minute, 15-minute and hourly), so the union of the datasets' time frames is available to research and to the agents' dev
# interface (lab.research.dev). Safe to re-run: only missing rows are added. Slow (hundreds of monthly
# archives and thousands of Coinbase pages); run it in the background.
#   scripts/backfill-intraday.sh [LAST_MONTH]   # default: last month, UTC
set -uo pipefail
cd "$(dirname "$0")/.."
LAST_MONTH="${1:-$(date -u -v-1m +%Y-%m 2>/dev/null || date -u -d 'last month' +%Y-%m)}"
failed=0
run() { echo "== lab data $*"; .venv/bin/lab data "$@" || { failed=$((failed + 1)); echo "!! failed: $*"; }; }

# Binance spot archive, 15-minute and 5-minute: ETH from 2017-08, XRP from 2018-05, SOL from 2020-08. The
# hourly bars of all four coins and BTC's 15m and 5m are in scripts/backfill.sh already; re-running a series
# re-downloads every archive, so they are left out here.
for spec in "ETHUSDT 2017-08" "XRPUSDT 2018-05" "SOLUSDT 2020-08"; do
  set -- $spec
  for interval in 15m 5m; do
    run binance-klines "$1" --market spot --interval "$interval" --from "$2" --to "$LAST_MONTH"
  done
done
# Binance USD-M perpetual hourly bars (signals only): ETH was the one missing.
run binance-klines ETHUSDT --market um --interval 1h --from 2020-01 --to "$LAST_MONTH"
# Coinbase (the trading venue): BTC from 2015-07, ETH from 2016-05, SOL from 2021-06.
for spec in "BTC-USD 2015-07-20" "ETH-USD 2016-05-18" "SOL-USD 2021-06-01"; do
  set -- $spec
  for granularity in 3600 900 300; do
    run coinbase-candles "$1" --granularity "$granularity" --start "$2"
  done
done
run status >/dev/null
echo "intraday backfill finished with $failed failed step(s)"
exit $((failed > 0))
