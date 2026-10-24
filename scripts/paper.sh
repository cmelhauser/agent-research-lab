#!/usr/bin/env bash
# Hourly paper-trading runner for the four simulated accounts (incumbent sma100+voltarget, shadow
# btc+eth-ensemble, dollar-weak, diversifier-etf). The three crypto accounts make the day's decision once,
# after the previous UTC day's Coinbase candle has closed; the ETF account acts when a new trading day's
# Yahoo bars are available; otherwise nothing happens. Scheduled by launchd (scripts/install-paper.sh).
# The accounts are simulated. After them the ETF sleeves are traded on the owner's Alpaca PAPER account (a
# simulated brokerage account; the adapter knows no live host) if .env holds ALPACA_API_KEY, ALPACA_API_SECRET and
# ALPACA_ACCOUNT_NUMBER; without all three nothing is sent. Crypto has its own Alpaca paper account (ALPACA_CRYPTO_*), traded by the pilot executor. Appends to data/logs/paper.log; the accounts live in
# paper/.
set -uo pipefail
unset LAB_DATA_DIR  # a stray export would send these snapshots to another checkout's data
cd "$(dirname "$0")/.."
mkdir -p data/logs
{
  echo "== $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  # The dollar-weak account refreshes the dollar index from FRED; the key comes from the macOS Keychain and is
  # never printed (if it is missing, the account uses the values already stored).
  FRED_API_KEY="$(security find-generic-password -s FRED_API_KEY -w 2>/dev/null || true)" \
    .venv/bin/lab paper run --account all
  echo "paper exit=$?"
  if [ -f .env ] && grep -q '^ALPACA_ACCOUNT_NUMBER=.' .env; then
    .venv/bin/lab paper etf-orders --env-file .env --send
    echo "alpaca etf exit=$?"
    .venv/bin/lab paper alpaca-track
  fi
  # The crypto Alpaca paper account stands in for the Binance.US pilot: the same executor, stop rules, fill log
  # and kill switch (paper/pilot/HALT). It needs the pilot deposit recorded (lab paper fill --deposit) first.
  if [ -f .env ] && grep -q '^ALPACA_CRYPTO_ACCOUNT_NUMBER=.' .env; then
    .venv/bin/lab paper sync --venue alpaca-crypto --env-file .env
    echo "alpaca crypto sync exit=$?"
    LAB_LIVE_TRADING=1 .venv/bin/lab paper execute --live --venue alpaca-crypto --env-file .env
    echo "alpaca crypto execute exit=$?"
  fi
} >> data/logs/paper.log 2>&1
