# agent-research-lab

A testbed for training AI agents by iteration, then cloning, swarming and deploying the ones that pass. "Training" here means improving an agent's prompts, skills, tools and settings against fixed acceptance criteria. No model weights change. The work is orchestrated by Claude Code on a Claude subscription.

The first real agent will be a Bitcoin trading bot built on ICT ("Inner Circle Trader") concepts, combined with crypto-wide and macroeconomic signals. The plan is in [docs/PLAN.md](docs/PLAN.md).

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
  - Coinbase is the primary venue, the Binance public archive is secondary, plus DefiLlama, CoinMetrics, CoinGecko and FRED.
  - An hourly recorder captures the series that have no free history.
- **Research** (`lab/research/`) runs the training-data analyses: which timeframe carries a signal, which macro series lead BTC, a causal GARCH volatility filter and ARIMA skill. Each writes a report to `docs/research/results/`. Data from 2025-01-01 on is a locked holdout that these never read.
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
| M7 Bot training | parent plus a swarm of three clones trained; criteria not met (best Deflated Sharpe 0.44 vs 0.95); see `docs/research/results/swarm-findings.md` |
| M8 Paper trading | built (`lab paper run`, hourly via `scripts/install-paper.sh`): a classical trend rule (`sma100+voltarget`) passed its one-shot holdout; ICT agents and the perpetual-market and on-chain signals did not clear the bar |
| M9 More kinds of agent | ✅ `report-reader` (reads the lab's reports into structured data; trained 0.108 → 0.973, v2 1.0, `report-reader-v2` promoted) and `data-checker` (checks datasets against the lab's point-in-time invariants; 0.326 → 1.0 in one round, promoted). Both red-team passed. `test-writer` (spec in, test inputs out, graded by mutation testing) went 0.386 → 0.971 in one round and is promoted too, and so is `ledger-auditor` (checks agent ledgers against the lab's lifecycle rules; 0.409 → 1.0 in one round), and a sixth, `program-repair` (repairs a function with one small bug from examples; 0.333 → 0.978 in one round, red-team pass, promoted), and a seventh, `regex-synth` (writes a regular expression from positive and negative examples; 0.0 → 1.0 solve rate in one round, red-team pass, promoted), and an eighth, `datetime-extractor` (finds and normalises dates, times and zones in text; 0.17 → 0.95 F1 in one round, red-team pass, promoted). |

## Setup

Requires Python 3.12+ and macOS or Linux.

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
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
.venv/bin/lab research scan|leads|regime|forecast|thresholds|derivs|derivs-confirm|onchain|onchain-confirm|classical|classical-stress|portfolio    # reports
.venv/bin/lab backtest baseline                      # baseline ICT strategies, deflated by the search
.venv/bin/lab paper run|report [--account all]      # paper trading: simulated accounts, no orders
.venv/bin/lab backtest accept <agent>                # every gate before the one-shot holdout
.venv/bin/lab backtest holdout <agent> --confirm-one-shot
```

More detail for contributors (and for Claude Code) is in [CLAUDE.md](CLAUDE.md); how to contribute is in [CONTRIBUTING.md](CONTRIBUTING.md). Research notes are in [docs/research/](docs/research/).

## License

MIT, see [LICENSE](LICENSE). The acknowledgement to bvanhou is in [NOTICE](NOTICE).

This is research software, not investment advice.
