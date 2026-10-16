#!/usr/bin/env bash
# Hourly paper-trading runner: makes the day's decision once, after the previous UTC day's candle has
# closed, and does nothing otherwise. Scheduled by launchd (scripts/install-paper.sh). No orders are sent;
# the account is simulated. Appends to data/logs/paper.log; the account itself lives in paper/.
set -uo pipefail
cd "$(dirname "$0")/.."
mkdir -p data/logs
{
  echo "== $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  # The dollar-weak account refreshes the dollar index from FRED; the key comes from the macOS Keychain and is
  # never printed (if it is missing, the account uses the values already stored).
  FRED_API_KEY="$(security find-generic-password -s FRED_API_KEY -w 2>/dev/null || true)" \
    .venv/bin/lab paper run --account all
  echo "paper exit=$?"
} >> data/logs/paper.log 2>&1
