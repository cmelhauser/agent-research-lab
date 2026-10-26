# agent-research-lab

A testbed for training AI agents by iteration, then cloning, swarming and deploying the ones that pass. "Training" here means improving an agent's prompts, skills, tools and settings against fixed acceptance criteria. No model weights change. The work is orchestrated by Claude Code on a Claude subscription.

The trading side started with ICT ("Inner Circle Trader") bots, which failed their pre-registered bars; what survived is a small set of trend rules, now run as simulated paper accounts and, since 2026-10-24, as a trial on two Alpaca paper accounts. The end goal is a profitable swarm with funded crypto prop-firm accounts as one lane, with firm rule sets used as a test family rather than as design targets. The big-picture plan is [docs/PLAN-swarm-profit.md](docs/PLAN-swarm-profit.md), what to do next is in [NEXT_STEPS.md](NEXT_STEPS.md), and the older plans are [docs/PLAN.md](docs/PLAN.md) (lab) and [docs/PLAN-prop.md](docs/PLAN-prop.md) (prop, paused).

## Credit

The idea for this lab, an agent testbed that trains agents by iterating on their files against hidden acceptance tests, and the inspiration for the repository come primarily from **[bvanhou](https://github.com/bvanhou)**. The implementation and its design choices here (the ledger, the guard, the overfitting controls, the trading research) are this project's own, and any mistakes are ours. See [NOTICE](NOTICE).

## How it works

- **Agents** live in `agents/<name>/`:
  - `spec.yaml`: goal, pass/fail criteria, budget.
  - `tools/`, `skills/`, `prompts/`: what the agent is made of.
  - `evals/`: a hidden test suite, hash-locked.
  - `ledger.jsonl`: an append-only history committed to git.
- **Training** (`/train-agent <name>` in Claude Code) repeats a loop:
  - A **builder** subagent edits the agent's files.
  - `lab check-diff` confirms it only touched files it's allowed to.
  - `lab eval` scores it on the hidden tests in an isolated process.
  - The loop stops when the agent passes or the budget runs out, and a **red-team** subagent then reviews the result.
- **Honest scoring:**
  - A `PreToolUse` hook (`lab/guard.py`) keeps builders out of tests, reference solutions, holdout data and git history.
  - Every evaluation counts as a trial, so later overfitting penalties (Deflated Sharpe Ratio, Probability of Backtest Overfitting) know how many variants were tried.
  - Promoting an agent needs a passing review and your decision.
- **Data** (`lab/data/`) is stored point in time: every row records when it could first have been known, and features may only use data available before each decision.
  - Coinbase is the primary venue, the Binance public archive is secondary, plus DefiLlama, CoinMetrics, CoinGecko, FRED and Yahoo Finance (daily ETF and stock bars).
  - An hourly recorder captures the series that have no free history.
- **Research** (`lab/research/`) runs pre-registered studies on pre-2025 data (timeframe scan, macro leads, volatility and forecast models, classical trend rules, portfolio and ensemble batches, diversifier sleeves, the prop-firm challenge simulator) and writes each report to `docs/research/results/`. Every search is counted for the Deflated Sharpe penalty. Data from 2025-01-01 on is the holdout: a study reads it only through a one-shot `*-holdout` command that refuses a second run, and the descriptive prop-firm and hypothetical reports say when they read it.
- **Paper trading** (`lab/paper/`) runs four simulated accounts hourly (the incumbent `sma100+voltarget` on BTC, the shadow `btc+eth-ensemble`, `dollar-weak`, and the three diversifier ETF sleeves) against public prices with fees and slippage, plus a `sol-trend` observation account and a `swarm` account that votes the four into one target book under a prop-style sizer and an hourly intraday guard, and `lab paper report` flags any drift from the backtests. Nothing in `lab paper run` sends orders. The own-capital pilot tooling (`lab/execution/`: order sheet, daily executor with stop rules and a kill switch, a Binance.US adapter that has never held a live key) and the Alpaca **paper** adapters (a stock account for the ETF sleeves, a crypto account standing in for the Binance.US pilot) live beside it; the Alpaca keys stay in your `.env`/secret store, never in the repo.
- **Backtests** (`lab/backtest/`) run strategies bar by bar with fees, slippage and funding, and score them with the Deflated Sharpe Ratio, the probability of backtest overfitting and purged cross-validation. Trading agents are scored on a validation period; the final holdout is run once.
- **Features** (`lab/features/`) are causal ICT detectors: swings, market structure, liquidity sweeps, fair value gaps, order blocks, optimal trade entry, premium/discount, killzones and prior-day levels. Each is proven by truncation-invariance tests to never look ahead.

## Status

| Milestone | Status |
|---|---|
| M1 Lab framework | ✅ |
| M2 Training loop | ✅ (toy agent trained 0.6 → 1.0, red-team passed) |
| M3 Data layer | ✅ (12 crypto datasets since 2015, 9 FRED series, hourly recorder) |
| M4 ICT detectors | ✅ |
| M5 Time-series / macro layer, timeframe scan | ✅ (reports in `docs/research/results/`) |
| M6 Backtest and overfitting controls | ✅ |
| M7 Bot training | the parent, a swarm of three clones, and `ict-bot-v2`/`v3` trained; criteria not met (best Deflated Sharpe 0.44 against the original 0.95 bar, 0.43 against the relaxed 0.5); see `docs/research/results/swarm-findings.md` |
| M8 Paper trading | ✅ six simulated accounts (four strategies, `sol-trend`, the `swarm`), hourly via `scripts/install-paper.sh`: `sma100+voltarget` (from 2026-10-15), `btc+eth-ensemble` and `dollar-weak` (2026-10-16), the diversifier ETF sleeves (2026-10-18); each passed a one-shot holdout first; ICT agents and the perpetual-market and on-chain signals did not clear the bar |
| Prop-firm track | P1 challenge simulator and P2 sizing/guard layers done (`lab research prop`, `prop-layers`); the current strategies fit no-clock, static-floor evaluations only; next the short-side trial and mock evaluations; see `docs/PLAN-prop.md` |
| M10 Pilot and Alpaca trial | tooling built and tested: order sheet, executor, Binance.US and Alpaca adapters, shortfall and tracking reports; **no real money has traded**; the Alpaca paper trial (stock + crypto accounts, hourly from the Mac) started 2026-10-24; see `docs/PLAN-pilot-own-capital.md` and `docs/PLAN-swarm-profit.md` |
| Quality bar | `scripts/check.sh` (ruff, pylint 10/10, 100% coverage, every definition documented); `scripts/mutation.sh` (on-demand mutation testing of the money path, the statistics and the prop simulator's core); Hypothesis property tests |
| M9 More kinds of agent | ✅ `report-reader` (reads the lab's reports into structured data; trained 0.108 → 0.973, v2 1.0, `report-reader-v2` promoted) and `data-checker` (checks datasets against the lab's point-in-time invariants; 0.326 → 1.0 in one round, promoted). Both red-team passed. `test-writer` (spec in, test inputs out, graded by mutation testing) went 0.386 → 0.971 in one round and is promoted too, and so is `ledger-auditor` (checks agent ledgers against the lab's lifecycle rules; 0.409 → 1.0 in one round), and a sixth, `program-repair` (repairs a function with one small bug from examples; 0.333 → 0.978 in one round, red-team pass, promoted), and a seventh, `regex-synth` (writes a regular expression from positive and negative examples; 0.0 → 1.0 solve rate in one round, red-team pass, promoted), and an eighth, `datetime-extractor` (finds and normalises dates, times and zones in text; 0.17 → 0.95 F1 in one round, red-team pass, promoted). |

## Setup

Requires Python 3.12+ and macOS or Linux.

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'   # add ,mutation for scripts/mutation.sh
git config core.hooksPath .githooks      # run every quality gate before each commit
scripts/check.sh                         # ruff, pylint 10/10, tests at 100% line+branch coverage
```

Data:

```bash
scripts/backfill.sh                      # historical backfill into data/ (gitignored); safe to re-run
scripts/install-recorder.sh              # hourly launchd job for snapshots with no free history
.venv/bin/lab data status                # what's stored
```

FRED needs a free API key. Keep it in the macOS Keychain and export it as `FRED_API_KEY`; never commit it.

## Commands

```bash
.venv/bin/lab list | status <agent> | lock-evals <agent> | eval <agent> | clone <src> <new>
.venv/bin/lab train start|status|stop <agent>  |  check-diff <agent>  |  review <agent> ...
.venv/bin/lab promote <agent> --note "..."
.venv/bin/lab data <source> --help
.venv/bin/lab research scan|leads|regime|forecast|thresholds|derivs|derivs-confirm|onchain|onchain-confirm|classical|classical-stress|portfolio|improvements|basket|moments|timeseries|ensemble|ensemble-two|ensemble-three|altcoins|analog|swarm-long|split-account|gate|threads|memory|variants|gate-prop|gate-forward|diversifiers|banking|strc|hypothetical|prop|prop-layers   # reports
.venv/bin/lab research classical-holdout|portfolio-holdout|ensemble-holdout|diversifiers-holdout|ensemble-three-holdout|altcoins-holdout --confirm-one-shot   # one-shot, refuses a second run
.venv/bin/lab backtest baseline                      # baseline ICT strategies, deflated by the search
.venv/bin/lab paper run|report|watch [--account incumbent|shadow|dollar|etf|sol|swarm|all]   # simulated paper accounts, no orders
.venv/bin/lab paper orders|fill|pilot|alerts|shortfall|sync|execute   # own-capital pilot tools; execute is a dry run unless --live and LAB_LIVE_TRADING=1
.venv/bin/lab paper ping|ping-alpaca [--account stock|crypto] --env-file .env   # read-only connection checks, no secrets printed
.venv/bin/lab paper etf-orders [--send] | alpaca-track   # the ETF sleeves on the Alpaca PAPER stock account
scripts/mutation.sh [pattern]                        # mutation testing; fails on a survivor not in docs/research/mutation-equivalents.txt
.venv/bin/lab backtest accept <agent>                # every gate before the one-shot holdout
.venv/bin/lab backtest holdout <agent> --confirm-one-shot
```

More detail for contributors (and for Claude Code) is in [CLAUDE.md](CLAUDE.md); how to contribute is in [CONTRIBUTING.md](CONTRIBUTING.md). Research notes are in [docs/research/](docs/research/).

## License

MIT, see [LICENSE](LICENSE). The acknowledgement to bvanhou is in [NOTICE](NOTICE).

This is research software, not investment advice.
