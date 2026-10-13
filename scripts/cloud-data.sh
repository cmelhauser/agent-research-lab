#!/usr/bin/env bash
# Market data a cloud session needs to develop and score trading agents: Binance spot
# hourly bars up to the end of the validation period. The 2025 holdout is never fetched
# here. Needs the environment's network allowlist to include data.binance.vision.
set -euo pipefail
cd "$(dirname "$0")/.."
.venv/bin/lab data binance-klines BTCUSDT --market spot --interval 1h --from 2017-08 --to 2024-12
