#!/usr/bin/env bash
# Hourly recorder: snapshots that can't be backfilled later (Coinbase perpetual
# funding and open interest, CoinGecko global market), plus an incremental
# refresh of Coinbase International funding. Scheduled by launchd on the Mac
# (scripts/install-recorder.sh). Appends to data/logs/record.log.
set -uo pipefail
cd "$(dirname "$0")/.."
mkdir -p data/logs
{
  echo "== $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  .venv/bin/lab data record
  echo "record exit=$?"
  .venv/bin/lab data coinbase-intx-funding
  echo "intx exit=$?"
} >> data/logs/record.log 2>&1
