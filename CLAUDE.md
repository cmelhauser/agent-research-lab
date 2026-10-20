# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Purpose

A testbed for training agents by iteration (the idea and inspiration come primarily from bvanhou; see `NOTICE`; MIT-licensed, see `LICENSE`): improving their prompts, skills, tools and configs against fixed acceptance criteria. No model weights are trained. The trading side began with ICT bots (they failed their bars) and now runs four simulated paper accounts of trend rules; since 2026-10-18 the end goal is funded prop-firm accounts. Design and milestones are in `docs/PLAN.md`; the prop-firm track is in `docs/PLAN-prop.md`. Research notes that later milestones depend on are in `docs/research/`:
- `claude-code-orchestration.md`
- `data-sources.md`
- `quant-validation.md`: overfitting formulas and look-ahead guardrails.
- `ict-definitions.md`: the exact detector rules.
- `acceptance-bar.md`: simulations of what the Deflated Sharpe and fold-win criteria can detect, and the recommended bar.
- `daily-bots-survey.md`, `diversifiers-notes.md`, `strc-notes.md`, `cash-and-profit-banking.md`: background for the paper accounts and the sleeves.
- `preregistration-*.md`: every study's plan, committed before it ran; `holdout-records.jsonl` lists the spent holdouts.

Read the relevant note before extending that area.

## Commands

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'   # setup
git config core.hooksPath .githooks                          # enable the pre-commit gate
scripts/check.sh [lint|test]                                 # every gate (or half): ruff, ruff format, pylint 10/10, pytest at 100% coverage
.venv/bin/pytest tests/test_cli.py::test_promote_guards      # single test (coverage gate applies to full runs)
.venv/bin/pytest --no-cov -k ledger                          # subset without the coverage gate
.venv/bin/ruff format .                                      # auto-format
.venv/bin/lab list | lock-evals <a> | eval <a> | status <a> | clone <src> <new>
.venv/bin/lab train start|status|stop <a>  |  check-diff <a>  |  review <a> --verdict pass|fail --note ...
.venv/bin/lab promote <a> --note "..."                     # user's decision; needs a passing review of the latest trial
.venv/bin/lab data status                                  # datasets in data/ with rows, ranges, hashes
.venv/bin/lab research scan|leads|regime|forecast|thresholds|derivs|derivs-confirm|onchain|onchain-confirm|classical|classical-stress|classical-holdout|portfolio|portfolio-holdout|improvements|basket|diversifiers|diversifiers-holdout|ensemble|ensemble-two|ensemble-holdout|ensemble-three|ensemble-three-holdout|altcoins|altcoins-holdout|p8|gate|gate-holdout|threads|memory|analog|swarm-long|split-account|moments|timeseries|banking|strc|hypothetical|prop|prop-layers  # reports -> docs/research/results/ (the *-holdout ones take --confirm-one-shot)
.venv/bin/lab data <source> --help                         # coinbase-candles, coinbase-perp, coinbase-intx-funding, binance-{klines,funding,metrics}, defillama-stablecoins, defillama-usdc, coinmetrics-mcap, coinmetrics-onchain, coingecko-global, fred, yahoo-daily, record
scripts/backfill.sh                                        # historical backfill of every source with free history (slow; safe to re-run)
scripts/install-recorder.sh [--uninstall]                  # hourly launchd recorder for snapshots that can't be backfilled
.venv/bin/lab paper run|report [--account incumbent|shadow|dollar|etf|sol|swarm|all]  # paper trading: simulated accounts (incumbent sma100+voltarget; shadow btc+eth-ensemble; dollar-weak; diversifier ETFs)
.venv/bin/lab paper watch                                  # a watch-only STRC note (no account)
scripts/install-paper.sh [--uninstall]                     # hourly launchd job that runs `lab paper run --account all`
```

To train an agent, use the `/train-agent <name>` skill (`.claude/skills/train-agent/SKILL.md`). It runs builder rounds, the `check-diff` audit, a commit, and `lab eval` until `lab train status` says stop, then a red-team review.

The quality bar is enforced, not aspirational. `scripts/check.sh` runs every gate in the pre-commit hook: ruff, ruff format, pylint 10/10 and pytest (parallel, with xdist) at 100% line+branch coverage of `lab/`. `scripts/check.sh lint` and `scripts/check.sh test [pytest args]` run the halves. CI (`.github/workflows/ci.yml`) splits them to save minutes: one `lint` job, `test` on Ubuntu with Python 3.12 (no coverage) and 3.14 (the 100% coverage gate), and an on-demand `portability` job (Actions > CI > Run workflow) on macOS (3.14) and Ubuntu (3.13); there is no schedule. Code that can only run as a subprocess entry point is excluded from coverage via `exclude_also` in `pyproject.toml`. Test its body in-process instead (see `test_worker_in_process`).

Test ids must be deterministic for xdist: give `parametrize` cases explicit `ids` when the values contain timestamps or object addresses.

## Architecture

- **Agent package:** `agents/<name>/` contains:
  - `spec.yaml`: `name`, `goal`, `primary_metric`, `acceptance` criteria, `budget`, `eval_timeout_s`. Strictly validated; unknown keys are errors.
  - `tools/`
  - `evals/run.py`: defines `evaluate(agent_dir) -> dict[str, float]`.
  - `runs/`: one scorecard JSON per eval.
  - `ledger.jsonl`
- **The ledger is the source of truth** (`lab/ledger.py`). It's an append-only JSONL file, committed to git and merged with `merge=union` (`.gitattributes`). Agent state (status, parent, eval lock, trials) is rebuilt by replaying it sorted by `ts`. It lives in git rather than a local database so Mac and cloud-session runs all count toward one trial total.
- **Never delete or rewrite ledger lines or scorecards.** `trial_count` is the trial count N for the Deflated Sharpe / Probability of Backtest Overfitting penalties.
- **Eval integrity** (`lab/integrity.py`): `lab lock-evals` records a SHA-256 of `evals/` in the ledger. `lab eval` refuses to score if `evals/` no longer matches. Re-locking after trials prints a warning and is recorded.
- **Eval isolation** (`lab/evals.py`): `evals/run.py` runs via `lab/_eval_worker.py` in a separate `python -I` process with a timeout. Results come back through a temporary file, so eval code may print. Metrics must be finite numbers.
- **Lifecycle:** `draft → training → candidate → promoted → deployed` (+ `retired`), enforced by `TRANSITIONS`; `deployed` is reserved for a future `lab deploy` and no command sets it yet.
  - A passing eval moves a draft or training agent to `candidate`.
  - `promote` requires all of: the latest eval passed, it ran on committed code (`git_sha` without `-dirty`; the agent's own `runs/` and ledger are ignored when checking), it ran under the current eval lock, and a `--note`.
- **Budgets** (`lab/budget.py`): spec values can only tighten `PLAN_LIMITS[LAB_PLAN]`, never loosen them. The default plan is `pro`: at most 5 parallel agents, 8 rounds, plateau patience of 2.
- **CLI exit codes:** 0 ok/passed, 1 eval ran but didn't pass, 2 error (`LabError`).
- Ledger records carry `actor` (`LAB_ACTOR`, e.g. `evaluator`) and `env` (`local` or `cloud`, detected from `CLAUDE_CODE_REMOTE`, overridable with `LAB_ENV`). Hostnames aren't recorded.

## Data layer (`lab/data/`)

- **Point in time.** Every stored row has `event_time` (the period it describes) and `available_at` (when it could first have been known), both `datetime64[us, UTC]`. Features may only join on `available_at` strictly before the decision time: use `pit.asof_join`, never a plain merge. When a source gives only a date, `available_at` is set conservatively late (daily data: +1 day; FRED: first-release date +1 day; Binance metrics: +5 min).
- **The store** (`store.py`) holds one Parquet file per dataset under `data/` (gitignored; override with `--data-dir` or `LAB_DATA_DIR`), plus `data/manifest.json` with SHA-256 hashes. Writes keep the **first** value seen for each key, so a source revising history never rewrites what we recorded.
- **Sources:**
  - `coinbase.py`: #1 venue.
  - `binance.py`: #2, the archive only. It verifies checksums and handles ms/µs timestamps and missing headers.
  - `market.py`: DefiLlama, CoinMetrics, CoinGecko.
  - `yahoo.py`: daily bars, adjusted closes and dividends from Yahoo's unofficial chart endpoint (ETFs, STRC, GBTC, XRP); one request per symbol, explicit period (never `range=max`, which returns monthly bars).
  - `macro.py`: FRED first releases. It fetches vintage dates and requests them in windows of 2,000, which is FRED's per-request limit. Availability is never before the observation's own date, because holiday placeholders are published early.
    - Needs `FRED_API_KEY`, which the user keeps in the macOS Keychain (service `FRED_API_KEY`). Load it for one command with `FRED_API_KEY="$(security find-generic-password -s FRED_API_KEY -w)"`. Never print or commit it.
- Coinbase perp funding and CoinGecko dominance have **no free history**: `lab data record` must run hourly (`scripts/install-recorder.sh`). Gaps in that record can't be repaired later.
- Tests never touch the network. Fetchers take an `HttpClient`, the tests pass `tests/fakes.py` doubles, and `lab.data.cli.make_client`/`now` are monkeypatched. Check new fetchers against live endpoints with a scratch `--data-dir` before trusting them.

## Features (`lab/features/`)

- **Detectors live in the protected harness**, not in agent packages, so builders can tune `IctParams` but can't redefine a concept to peek at the future. Exact rules are in `docs/research/ict-definitions.md`.
- **Causal contract:** each detector returns one row per bar, and row *i* uses only bars 0..*i*. Patterns that need later bars (swings) appear on the bar that confirms them.
  - `tests/test_features_causality.py` enforces this by truncation invariance and a future-rewrite canary for every detector. Any new detector must be added to its `detectors()` table.
- **Bearish logic is the bullish helper on `Chart.mirror()`** (negated prices, highs and lows swapped). Don't write separate bear code.
- **Behaviour check after refactors:** the detector counts on the full Coinbase hourly history are recorded in `docs/research/ict-definitions.md`. Re-run them and confirm they're unchanged.

## Research (`lab/research/`)

- **The holdout.** `split.HOLDOUT_START` (2025-01-01) divides research from the locked final test. Every development study starts with `split.training(...)`, which cuts on `available_at`, and computes forward returns only afterwards, so no label reaches into the holdout. Tests prove that rewriting holdout rows doesn't change results. The holdout is read only by the one-shot `*-holdout` commands (spent six times so far, recorded in `docs/research/holdout-records.jsonl`: the classical rule, `btc+eth-ensemble`, dollar-weak and nfci-easing, the three diversifier sleeves, the four ensemble-three joiners, `sol-trend`) and by the descriptive `hypothetical`, `prop` and `prop-layers` reports, which say so. Spent holdouts are never used to tune.
- **Every search is counted.** Reports state how many tests were run and report false-discovery-adjusted `q` values. "Best" results are only drawn from tests that survive correction.
- **Causal models.** GARCH (`regime.py`) and ARIMA (`forecast.py`) refit on expanding windows and hold parameters fixed between refits; tests check truncation invariance.
- **Reports are regenerated, not hand-edited.** `lab research <report>` rewrites `docs/research/results/*.md` with the input data hashes. Re-run and commit them when the data or method changes. `scan` takes about four minutes.
- Timeframe scan data is Binance spot (5m, 15m, 1h native; 4h and 1d resampled from 1h) so the five timeframes are measured identically. `scripts/backfill.sh` fetches it.

## Signal families (`lab/features/derivs.py`, `onchain.py`, `lab/research/signal_study.py`)

- On-chain: CoinMetrics daily BTC metrics (`lab data coinmetrics-onchain`), joined point in time with a two-day availability lag because on-chain series are reconstructed and revised (`join_onchain`). The store keeps the first value we fetched, not the first published, so results on this data are somewhat optimistic.
- Both families run through `signal_study`: `Family` (signals from bars and store), `study_report` (development data) and `confirm_report` (validation, one-sided, Bonferroni). Add a family by writing a `Family` and registering its two reports in `lab/research/cli.py`.

### Perpetual-market features

- Binance perpetual funding, open interest, long/short ratios, taker flow and basis, joined **point in time** to spot bars (`join_derivatives`): funding and metrics use the latest row available strictly before the bar's close, and the perp price is the same period's bar. Metrics rows with zero open interest (Binance outages) are skipped.
- Binance perps are signals only; US users trade spot (Coinbase). Coverage for the full feature set starts 2020-10, so development data has only about 1.7 years of it.
- Workflow used: hypotheses written down first (`derivative_signals`), one development study, a rule that picks the leads (`derivs_report.preregistered_leads`), commit, then a one-shot confirmation on validation (`lab research derivs-confirm`). Follow it for any new signal source.

## Classical rules (`lab/research/classical.py`)

- Ten textbook long/flat rules on Coinbase daily BTC (SMA trend 50/100/200, time-series momentum 30/90/180, volatility targeting, and trend times volatility targeting), fixed in advance and all counted as trials, over the full 9.4 years before the holdout. Few trials over a long history is the lever the acceptance-bar simulations point to. Run `lab research classical`; the bars are Deflated Sharpe at least 0.75, Sharpe at least buy and hold's, drawdown at most half of buy and hold's.

- Portfolio study (`lab/research/portfolio.py`, `lab research portfolio`): three candidates (averaged SMA windows, BTC+ETH, both) against the incumbent under a decision rule written down first in `docs/research/preregistration-portfolio.md`. `btc+eth-ensemble` qualified on pre-2025 data and then passed its one-shot 2025+ holdout (`lab research portfolio-holdout`, spent: do not retune it; pre-registered in `docs/research/preregistration-portfolio-holdout.md`). A survey of what practitioners do is in `docs/research/daily-bots-survey.md`. The moments study (`lab/research/moments.py`, `lab research moments`, `docs/research/preregistration-moments.md`) tested EWMA, HAR and GARCH volatility forecasts, a skewness and kurtosis overlay, a PCA absorption-ratio overlay and an AR(5) signal against the shadow candidate: none replaced it, and the one risk reducer (`har-vol`) is mostly de-risking. The improvements study (`lab/research/improve.py`, `lab research improvements`) tested higher costs, interest on flat days, a Donchian-plus-SMA signal and inverse-volatility weights under a rule written down first (`docs/research/preregistration-improvements.md`): the candidate survived 50 bps costs and neither variant qualified. The basket study (`lab/research/basket.py`, `lab research basket`, pre-registered in `docs/research/preregistration-basket.md`) found a four-coin basket (BTC, ETH, LTC, BCH) clearly worse than BTC+ETH. The time-series study (`lab/research/timeseries.py`, `lab research timeseries`, `docs/research/preregistration-timeseries.md`) tested Kalman trend, Markov-switching variance, Hurst and lead-lag variants: none replaced the candidate. The ensemble study (`lab/research/ensemble.py`, `lab research ensemble`, `docs/research/preregistration-ensemble.md`) tested four new signal agents (rotation, macro risk-on, stablecoin liquidity, dip-buying) against a fixed entry rule: none earned a place, so no ensemble was built. A second batch (`lab/research/ensemble_two.py`, `lab research ensemble-two`, `docs/research/preregistration-ensemble-two.md`) of market-wide filters and a squeeze breakout found two agents (dollar-weak, nfci-easing) that earn a place and an ensemble that meets the replacement and risk-reducer rules on pre-2025 data; its one-shot 2025+ holdout (`lab research ensemble-holdout`, spent) confirmed dollar-weak but not nfci-easing, so the pre-registered trigger for a third paper account (both confirmed) was not met. The diversifier study (`lab/research/diversifiers.py`, `lab research diversifiers`, `docs/research/preregistration-diversifiers.md`) combined the crypto bucket with three ETF trend sleeves and found a risk reducer (about the same Sharpe at a third of the volatility). Its one-shot 2025+ holdout (`lab research diversifiers-holdout`, spent, `docs/research/preregistration-diversifiers-holdout.md`) confirmed all three sleeves and the ensemble check, with the caveat that the sleeve choice was partly informed by 2025-26 prices; the owner then approved one combined ETF paper account. `lab research hypothetical` (`lab/research/hypothetical.py`) is a descriptive report of the four paper accounts held 25% each, next to buy and hold, with a fee-sensitivity table; it reads 2025+ data and says so. `docs/research/preregistration-etf-forward.md` fixes an `etf-activity` agent (IBIT and ETHA dollar volume) to be evaluated only on 2026-10-19 to 2027-04-18 (one trial; a scheduled task runs it on 2027-04-19). The third batch (`lab/research/ensemble_three.py`, `lab research ensemble-three`, `docs/research/preregistration-ensemble-three.md`) tested ten agents (five macro filters, two USDC filters, a GBTC premium filter and two XRP rules): four joined on pre-2025 data, but their one-shot holdout (`lab research ensemble-three-holdout`, spent, `docs/research/preregistration-ensemble-three-holdout.md`) did not confirm an ensemble, so nothing was recommended. The altcoin study (`lab/research/altcoins.py`, `lab research altcoins`, `docs/research/preregistration-altcoins.md`, trials 65 to 68; its one-shot holdout `altcoins-holdout` is spent: `sol-trend` confirmed alone, ensemble check failed, nothing recommended) adds XRP and SOL (Binance spot daily bars, from 2021-01-01 because SOL starts in 2020-08) as `sol-trend`, `xrp-sol-trend`, a four-coin basket and a `breadth` filter on BTC and ETH, with descriptive correlation, beta, worst-day and funding tables;  The analog study (`lab/research/analog.py`, `lab research analog`, `docs/research/preregistration-analog.md`, trials 70 and 71) tested agents that predict from the most similar past windows (k-nearest neighbours on the shape of the last 20 daily or 72 hourly returns, library limited to windows whose forward return is already known): neither joined. `lab research swarm-long` (`lab/research/swarm_long.py`, no trials) runs the swarm through the simulator on a longer history (crypto swarm from 2017-09, full swarm from 2019-06) with a pass rate by the year an attempt starts; `lab research split-account` runs a fixed BTC/ETH/XRP/SOL split through the simulator. Intraday bars (5m, 15m, 1h; `scripts/backfill-intraday.sh`) reach builders only through `lab.research.dev.dev_intraday`. The gate study (`lab/research/gate.py`, `lab/research/pool.py`, `lab research gate`, `docs/research/preregistration-gate.md`, trials 75 to 77) clustered all 25 agents (including those that never earned a place) and tested a trailing-performance gate and ridge and boosted-stump gates that learn when to trust each cluster: no variant beat the current swarm or the equal mix of every agent, though the trailing gate cut volatility and the 2022 loss; the swarm keeps equal votes. Its risk-reducer follow-up (`lab research gate-holdout`, `docs/research/preregistration-gate-holdout.md`, trial 78) is written but not run: it needs the owner's go-ahead and `--confirm-one-shot`. `lab research threads` (`lab/research/threads.py`, descriptive) reports the common threads and differences among the agents (who votes alike, what the size of the consensus went with, when dissent paid, which regimes each agent works in); it is the evidence base for the memory swarm (`lab/research/memory.py`, `lab research memory`, `docs/research/preregistration-memory.md`, trials 79 and 80), which weights agents by an online, context-keyed memory of their gains over the swarm: neither variant beat `gate-trailing`, and both landed close to the equal mix of every agent, so they are forward-test candidates only. A profit-banking simulation (`lab/research/banking.py`, `lab research banking`, `docs/research/preregistration-banking.md`, `docs/research/cash-and-profit-banking.md`) shows what moving part of the gains to a bank balance does to total wealth.

## Prop-firm track (`docs/PLAN-prop.md`)

- The end goal since 2026-10-18 is funded crypto prop-firm accounts. Firm rule sets are a **test family** (`lab/research/prop.py`, `lab research prop`, pre-registered in `docs/research/preregistration-prop-simulator.md`): 192 rule shapes, strategies scored by their weak quartile across the family, never a best cell. Time limits and trailing floors are what bind, so the owner chose to target **no-clock, static-floor** firms; decisions are made on that 32-cell sub-family. P2 (`lab research prop-layers`, `docs/research/preregistration-prop-layers.md`) added two execution layers inside the simulator, a floor-aware sizer and an hourly daily-loss guard; under the pre-registered rule the two together are adopted for every strategy. The simulator adds no trials; the layers counted two (55 total). P8 (`lab/research/p8.py`, `lab research p8`, `docs/research/preregistration-p8-press.md`, trials 73 and 74) tested pressing the size back to 1.0 while the account is ahead: it lowered the pass rate, so nothing was adopted. The allocator report also lists one-lever sensitivities (the decided outcome of a no-clock firm, the fee refund where the firm states one, up to four funded years); the corrected value per attempt is about break-even. P3 (`lab/research/short_trend.py`, `lab research short-trend`, `docs/research/preregistration-short-trend.md`, trial 56) tested the trend signal allowed to go short on perpetuals with funding charged: it failed all four pre-registered conditions, so the long/flat candidate stays the base and its `short-trend-holdout` command is never to be run.

## Paper trading (`lab/paper/`)

- **No orders, no keys.** A simulated spot broker (`broker.py`: fees and slippage on every fill) follows the pre-selected rule `sma100+voltarget` against Coinbase's public daily candles and ticker (`runner.py`). It decides at most once per UTC day, after the previous day's candle has closed, from closed bars only; running it every hour (`scripts/install-paper.sh`, launchd, minute 20) is safe and idempotent.
- **A shadow account** (`shadow.py`, `paper/btc-eth-ensemble/`) follows `btc+eth-ensemble` (half the capital on BTC-USD and half on ETH-USD, averaged SMA windows) next to the incumbent's, from the day it first runs. `lab paper run --account all` (what `scripts/paper.sh` runs) makes every account's decision; the default account is the incumbent only.
- **A third account** (`dollar.py`, `paper/dollar-weak/`) follows `dollar-weak` (BTC and ETH, half each, long while the broad dollar index is below its 100-observation average, otherwise cash). Its index is refreshed from FRED daily by `scripts/paper.sh` using the Keychain key (never printed); without a key the stored values are used. `--account all` runs all four.
- **A fourth account** (`etf.py`, `paper/diversifier-etf/`) follows the three confirmed ETF sleeves (`defensive-trend`, `faber-4`, `managed-futures`, a third of the capital each; `docs/research/results/diversifiers-holdout.md`). It works on end-of-day total-return bars from Yahoo (unofficial endpoint, one request per ticker, only when a new trading day is due), keeps its holdings as weights and charges the fee plus slippage on turnover, reading the 200-day rule one bar before the newest closed bar like the backtest. `--account etf` runs it alone; `--account all` includes it. It tracks the average of the three sleeves' backtests.
- **A swarm account** (`swarm.py`, `paper/swarm/`) is the ensemble of the other four: each enabled member gets an equal vote, their exposures are added into one target book (fractions of the swarm's equity), and its simulated equity follows the members' logged returns scaled by the prop floor-aware sizer (10% static floor, 5% daily cap, the simulator's own `sizer_scale`). The daily guard is only evaluated at the close (a cap breach is flagged); intraday protection stays in the simulator. Every hourly run also applies an intraday guard: the book is valued at live tickers against the previous close and flattened for the rest of the UTC day when the estimated loss reaches 3% of equity (60% of the cap), with flatten and re-entry charged at 10 bps per side (`guard.jsonl`). Members without a vote are listed with the reason: `sol-trend` (its own observation account `sol.py`, `paper/sol-trend/`) was confirmed alone by its holdout (`docs/research/results/altcoins-holdout.md`, spent) but failed the ensemble check, and the XRP agents never earned a place. The ETF members' tickers cannot be traded at a crypto prop firm, so the book's ETF rows are a ballast view, not a prop order list. `--account all` runs it last. No orders, no keys, no fee.
- **The incumbent's account lives in `paper/sma100-voltarget/`** (`state.json`, append-only `trades.jsonl` and `equity.jsonl`), which is gitignored because the launchd job rewrites it; copy snapshots into `docs/research/results/` when reporting. Do not hand-edit it.
- `lab paper challenge [--account ...]` (`challenge.py`, milestone P5 of `docs/PLAN-prop.md`) runs each account's logged equity through the 32 no-clock, static-floor rule shapes and reports cells passed, failed and open, the worst day and the distance to the floors; daily closes only, no trades, no trials. The Monday snapshot task includes it.
- `lab paper report` compares the paper equity with the rule's backtest from the same start date and flags a gap above two percentage points as DRIFT. Plan: four to eight weeks of paper trading before real money is even discussed, and real trading needs the owner's explicit approval, position limits and a kill switch.

## Backtests and trading agents (`lab/backtest/`)

- **Engine** (`engine.py`): a strategy returns target positions in [-1, 1] decided at each bar's close. They are filled at the next open, with fees and slippage per side and optional perpetual funding. `assert_causal` re-runs the strategy on truncated data and fails if any earlier position changes.
- **Statistics** (`metrics.py`, `pbo.py`, `cv.py`): PSR, Deflated Sharpe, MinTRL, drawdown, CSCV Probability of Backtest Overfitting, purged k-fold and CPCV (`cv.py` is reference code exercised by the tests; acceptance uses `fold_win_share` and `pbo.pbo_cscv`). Formulas are in `docs/research/quant-validation.md`.
- **Three periods** (`lab/research/split.py`): development (before 2023-01-01, builders may use freely), validation (2023-2024, scored by the eval suite on every trial), and the holdout (2025-01-01 on, never read until the final acceptance run).
- **Scoring** (`acceptance.py`): each trading agent's `evals/run.py` is a thin locked wrapper over `acceptance.evaluate`. Metrics include `dsr`, `alpha_t` (beta-neutral alpha t-statistic against buy and hold), drawdown, trades and `fold_win_share`. The Deflated Sharpe's trial count is 162 research trials plus every earlier evaluation of the agent's whole family (`lineage.py`: parent and clones), and its trial variance is floored at 1/T.
- **Two-stage bar** (`docs/research/acceptance-bar.md`). Stage A is the spec: `ict-bot-v2` needs `dsr >= 0.5`, `alpha_t >= 1`, drawdown <= 20%, trades >= 100 on validation. Stage B is `lab backtest accept` then `holdout`: red-team review, family-wide `dsr >= 0.5`, PBO < 0.2, ablations, then after the one-shot holdout the agent is **certified** only if pooled validation-plus-holdout `dsr >= 0.75` and `alpha_t >= 2` and the holdout alone has a positive Sharpe. The two older lineages (`ict-crypto-bot` and its first three clones) keep the original `dsr >= 0.95` / `fold_win_share >= 0.7` specs.
- `lab backtest baseline` regenerates `docs/research/results/baseline-backtest.md`.
- **Final acceptance** (`overfit.py`, `ablation.py`, `holdout.py`). `lab backtest accept <agent>` checks every gate and `lab backtest holdout <agent> --confirm-one-shot` runs the 2025+ holdout once, then records it in the ledger (a second run is refused). The gates:
  - the latest eval passed on committed code and was red-team reviewed (`lab/promotion.py`, shared with `lab promote`);
  - the Deflated Sharpe is at least the screening level (0.5) when counted over **every evaluation of the whole family** (parent plus clones, found through ledger lineage) plus the 162 research trials;
  - the Probability of Backtest Overfitting across all of the family's distinct strategies is below 0.2 (each strategy's validation returns are rebuilt from the git commit in its scorecard);
  - every layer in the strategy's `ablations()` makes it worse when removed (a strategy with none fails).
- **Swarms.** `lab clone` with `--goal` makes a variant with a different hypothesis. Run each clone in its own git worktree with its own `.venv` and `LAB_DATA_DIR` pointing at the shared data (`scripts/cloud-data.sh` fetches the needed bars in a cloud session). Clones are exempt from pylint's duplicate-code check.

## Roles and the guard

- Three subagents live in `.claude/agents/`: `builder` (sonnet), `evaluator` (sonnet) and `red-team` (opus, read-only).
- `lab/guard.py` is a `PreToolUse` hook (`.claude/settings.json`) that tells them apart by `agent_type`:
  - Builders may write only `agents/<name>/{tools,skills,prompts,dev,notes}/`. They can't read `evals/`, `tests/` (reference solutions live in `tests/fixtures/`) or holdout data, and can't run git or lab state commands.
  - Evaluators may write only `evals/`.
  - The main session is unrestricted.
- The guard must stay stdlib-only: it runs under the system `python3`. It fails closed on bad input, and fails open only if the file is missing, so a broken checkout can't lock up the session.
- `tests/test_claude_config.py` keeps the role names, hook matcher and skill commands in sync with the code.
- The guard is a tripwire, not a sandbox. `lab check-diff` after each builder round and the eval hash lock are the backstops.
- Public examples for builders go in `agents/<name>/dev/`. They must not overlap the hidden `evals/` cases.
- Builders may not read `data/` at all. Trading agents get development bars from `lab.research.dev` (data before 2023-01-01).

## Rules for training work

- Never put eval-suite contents into a builder prompt. Locked holdout data is never read during training.
- `agents/report-reader` is the second real agent (not trading): reads lab reports into structured data. Its suite is `agents/report-reader/evals/`; the reference solution is `tests/fixtures/report_reader_reference.py` and a frozen baseline is `tests/fixtures/baseline_read_report.py`, so training the live agent can't change what the lab's tests expect. If you must correct a suite case after a run, re-lock with a note naming it, as was done for `no_edge_pipes`.
- `agents/hello-agent` is the toy agent for exercising the training loop. Improving it through `/train-agent` is exactly what a builder is for. What's off-limits is the main session hand-editing its `tools/` outside a training run, which would bypass the ledger and review.
- The lab's own tests never use the live agent. `tests/fixtures/hello-agent/` is a frozen copy of the original 0.6 toy, and `tests/fixtures/fixed_words_to_number.py` simulates a successful builder. Training the live agent can't change what the tests expect. To re-run the loop from the 0.6 baseline, copy the fixture to a new agent name.
- During a training run the orchestrating session must not change the harness. If the harness blocks a run, stop the run and propose the fix as a separate change (see the train-agent skill).
- Exchanges: Coinbase is #1 (live data, paper and live trading). Binance is #2: its `data.binance.vision` archive and the Binance.US spot API only. Binance.com and Bybit APIs are geo-blocked from the US.
