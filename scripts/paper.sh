#!/usr/bin/env bash
# Hourly paper-trading runner: makes the day's decision once, after the previous UTC day's candle has
# closed, and does nothing otherwise. Scheduled by launchd (scripts/install-paper.sh). No orders are sent;
# the account is simulated. Appends to data/logs/paper.log; the account itself lives in paper/.
set -uo pipefail
cd "$(dirname "$0")/.."
mkdir -p data/logs
{
  echo "== $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  .venv/bin/lab paper run --account all
  echo "paper exit=$?"
} >> data/logs/paper.log 2>&1
