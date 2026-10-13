# Running a training run in a Claude Code cloud session

Cloud sessions use the same Pro allowance as local ones, so run one clone at a time there. Market data is gitignored, so each session downloads what it needs.

1. **Environment** (Claude Code on the web, environment settings):
   - Network access: Custom, allowing `data.binance.vision` (add `api.coinbase.com` and `api.stlouisfed.org` only if the run needs other data).
   - Setup script: `scripts/cloud-setup.sh && scripts/cloud-data.sh` (builds the virtualenv, then fetches Binance spot hourly bars up to the end of 2024; the 2025 holdout is never downloaded).
2. **Session:** pick this repository and branch `train/<clone>` (for example `train/ict-bot-tuned`), then send `/train-agent <clone>`.
3. **Results:** the session commits its ledger and scorecards to that branch. Merge the branch locally (ledgers use `merge=union`), then run `lab backtest accept <clone>`.

The Deflated Sharpe in the cloud session's own evals counts only that clone's trials. The family-wide count, which includes every sibling, is applied by `lab backtest accept`.
