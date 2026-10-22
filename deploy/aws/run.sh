#!/usr/bin/env bash
# One run of the pilot's hourly job inside the container:
#   1. pull the state (paper accounts, the pilot's fill log, the stored candles) from S3,
#   2. run the paper accounts (the swarm's decision for the day),
#   3. run the executor: a dry run unless LAB_EXECUTE=live AND LAB_LIVE_TRADING=1,
#   4. push the state back, whatever happened.
# Keys arrive as environment variables from Secrets Manager (BINANCE_US_API_KEY, BINANCE_US_API_SECRET,
# FRED_API_KEY); this script never prints the environment.
set -uo pipefail
: "${STATE_BUCKET:?set STATE_BUCKET to the S3 bucket that holds the state}"
cd /app

pull() {
  aws s3 sync "s3://${STATE_BUCKET}/paper" paper --only-show-errors
  aws s3 sync "s3://${STATE_BUCKET}/data" data --only-show-errors
}
push() {
  # No --delete: a failed run must never wipe the state.
  aws s3 sync paper "s3://${STATE_BUCKET}/paper" --only-show-errors
  aws s3 sync data "s3://${STATE_BUCKET}/data" --only-show-errors
}

pull || { echo "could not read the state from s3://${STATE_BUCKET}: stopping before anything runs" >&2; exit 2; }
trap push EXIT

lab paper run --account all || echo "paper accounts could not decide this hour (the executor will see a stale decision and stop buying)"

mode=()
if [ "${LAB_EXECUTE:-dry}" = "live" ]; then mode=(--live); fi
lab paper execute "${mode[@]}"
