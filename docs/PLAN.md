# Agent Research Lab: Plan

The idea for this lab and the inspiration for the repository come primarily from [bvanhou](https://github.com/bvanhou) (see `NOTICE`).

## 1. What "training" means here

We don't change model weights. Claude models can't be fine-tuned with a Claude subscription. An agent "learns" by improving the files that define it:

- **Instructions:** system prompts and Claude Code skills (`SKILL.md`)
- **Tools:** Python code the agent calls (data loaders, detectors, backtesters)
- **Parameters:** strategy configs, thresholds, model orders
- **Memory:** notes on what was tried and why it failed

A training loop has an agent propose changes to these files. An independent evaluator scores the result against fixed acceptance criteria. The loop repeats until the criteria pass or the budget runs out. Each iteration is a git commit, so you can diff, roll back, and audit every step.

## 2. Compute model (using your Anthropic plan)

| Work | Runs on | Billed to |
|---|---|---|
| Reasoning: research, design, code writing, critique | Claude Code (interactive, headless `claude -p`, cloud sessions, scheduled routines, workflows) | Your Claude subscription usage |
| Number crunching: data download, feature computation, backtests, ARIMA/VAR/GARCH fits | Python, locally or inside a cloud session's sandbox | Free (your machine) or the cloud session |
| Direct API calls with an `ANTHROPIC_API_KEY` | Anthropic API | Billed separately per token, not to the subscription |

Design rules that follow from this:

- **Keep heavy numeric work deterministic, in Python.** The LLM decides what to test. Python does the testing. This saves usage and makes results reproducible.
- **Every training run has a budget:** max iterations, max parallel agents, and a stop-on-plateau rule. Subscription usage resets on rolling windows with weekly caps, so long jobs should checkpoint and resume, not run in one marathon.
- **Use scheduled cloud routines for overnight iterations** and interactive sessions for review.

### Pro plan budget defaults

Pro has the smallest usage allowance, so `lab/budget.py` defaults to:

- **At most 5 agents running at once.** This applies to swarms and parallel subagents.
- **At most 8 training rounds per run.** The run stops early after 2 rounds without improvement.
- **Smaller, cheaper models for mechanical roles:** running the evaluator's scripts and fetching data. The larger model is kept for research, design, and red-team review.
- **Mac vs. cloud:**
  - Mac: interactive design and review, plus heavy backtest and model-fitting jobs that need the local data cache.
  - Cloud sessions: scheduled training rounds and paper-trading monitors, which pull data fresh or from a compact cached snapshot.

## 3. Lab architecture

```
agent-research-lab/
├── lab/                      # Core harness (Python package)
│   ├── ledger.py             # Append-only JSONL ledger per agent (status, parent, eval lock, trials), committed to git; lineage is rebuilt from it by backtest/lineage.py
│   ├── evals.py              # Run an agent's eval suite → scorecard JSON
│   ├── budget.py             # Iteration, parallelism, plateau limits
│   └── cli.py                # `lab list|lock-evals|eval|clone|promote|status|review|check-diff`, `lab train start|status|stop`, `lab data|research|backtest|paper ...`
├── agents/
│   └── <agent-name>/
│       ├── spec.yaml         # name, goal, primary_metric, acceptance, budget, eval_timeout_s
│       ├── skills/           # SKILL.md files the agent uses
│       ├── tools/            # Python tools specific to this agent
│       ├── evals/            # Test cases + scorers (evaluator-owned, see §4)
│       └── runs/             # Per-iteration scorecards + critique notes
├── .claude/
│   ├── skills/train-agent/   # The training loop as a Claude Code skill
│   └── agents/               # Subagent roles: builder, evaluator, red-team
└── data/                     # Parquet cache (gitignored)
```

### Roles (Claude Code subagents)

- **Builder:** edits skills, tools, and configs to improve the scorecard.
- **Evaluator:** runs the eval suite and reports scores. It can't edit the agent.
- **Red-team:** looks for leakage, overfitting, look-ahead bias, and reward hacking. It can veto promotion.

### Lifecycle

`draft → training → candidate (passed the criteria) → promoted (passed the red-team and your review) → deployed`

### Clone, swarm, recurse

- **Clone:** copy an agent package with a new `spec.yaml`, for example the same bot pointed at ETH or a different timeframe. The clone's ledger records its `parent`, and `lab/backtest/lineage.py` walks those links to find the whole family.
- **Swarm:** a workflow trains N variants in parallel, each with a different hypothesis. It keeps the top-k by score, mutates them, and repeats (population-based search). The swarm size comes from the budget.
- **Recursion:** the `train-agent` loop is itself an agent package with its own evals ("how many iterations and how much usage did it take to get agent X to its criteria?"). The lab can improve its own trainer. Depth is capped at 1 meta-level until the base loop is proven.

## 4. Guardrails that make the "training" honest

These matter more than anything else. An agent iterating against a backtest will overfit it.

1. **Locked holdout:** the last segment of data (for example, the most recent 12 months) is unreadable to the builder. Only the main session reads it, once, through `lab backtest holdout` or a `lab research *-holdout` command, and each run is recorded in `docs/research/holdout-records.jsonl`.
2. **Evaluator-owned evals:** builders can't edit `evals/` or scorers. This is enforced by the `PreToolUse` hook `lab/guard.py`, with `lab check-diff` after each builder round and the eval hash lock (`lab/integrity.py`) as the backstops.
3. **Trial counting:** every backtest variant gets logged. Promotion uses the **Deflated Sharpe Ratio** and **Probability of Backtest Overfitting** (CSCV), which penalize the number of things tried.
4. **Walk-forward validation:** criteria must hold on most folds, not just on average.
5. **"No edge" is a valid result.** The loop can end with "this hypothesis doesn't work", and that gets recorded as a finding.

## 5. First workflow: ICT crypto trading bot

### Phase 0: Turn ICT into code (Researcher)

ICT concepts are usually applied by eye. Every concept needs a deterministic, parameterized detector before anything can be tested:

| Concept | Testable definition (to be refined) |
|---|---|
| Liquidity pools | Clusters of equal highs/lows within tolerance ε; prior day/week/session highs and lows |
| Liquidity sweep | Price trades through a pool, then closes back inside within k bars |
| Market structure shift / break of structure | Swing-point break after a sweep, with a displacement candle ≥ m·ATR |
| Fair value gap | 3-candle imbalance: high[t-2] < low[t] (bullish), or the reverse |
| Order block | Last opposite candle before displacement |
| Optimal trade entry | Retracement into the 62–79% Fibonacci zone of the displacement leg |
| Premium/discount | Price relative to the 50% level of the dealing range |
| Killzones | London/NY session windows. Crypto trades 24/7, so test whether they matter at all |

Deliverable: detectors in the protected harness (`lab/features/ict.py`, rules in `docs/research/ict-definitions.md`) with unit tests on hand-labeled chart examples. They live outside the agent packages so builders can tune parameters but not redefine a concept.

### Scope

- **Traded asset:** Bitcoin only. Both spot (BTC-USD on Coinbase) and BTC perpetual futures (Coinbase for trading; Binance BTCUSDT perpetual history as a signal source).
- **Indicator-only assets:** SOL and other majors, plus total market cap, BTC dominance, and stablecoin supply. They are inputs to the model, not traded. ETH was indicator-only at first; since the portfolio study the shadow and dollar-weak paper accounts trade it, and the ETF account trades the three diversifier sleeves (all simulated).
- **Perpetual-only signals:**
  - Funding rate
  - Open interest
  - Basis: the gap between the perpetual and spot price
  - Long/short ratios

### Phase 1: Data layer (free sources only)

| Source | Data | Notes |
|---|---|---|
| **#1 Coinbase** | Spot BTC-USD candles from 2015-07-20. Nano BTC perpetual (`BIP-20DEC30-CDE`) candles from 2025-07-18 only. | Primary venue. **There is no public history of perpetual funding rates**, so a recorder must save the current rate every hour starting now. Coinbase International's BTC-PERP funding history (from 2023-04) is a signal-only stand-in. |
| **#2 Binance** | Archive: spot from 2017-08; perpetual candles, funding, and premium/mark/index prices from 2020-01; open interest and long/short ratios from 2020-09. Binance.US spot candles from 2019-09. | This is the deepest free perpetual-futures history, used for signals only. The loader must detect header rows and handle spot timestamps switching from ms to µs in 2025-01. |
| CoinMetrics Community + DefiLlama | BTC market cap; total stablecoin supply (from 2017-11) | No key needed. CoinGecko's free tier has **no full history of BTC dominance or total market cap**, so backtests use a proxy built from these two sources, and we record CoinGecko's `/global` snapshot hourly from now on. |
| FRED / ALFRED | Broad dollar index, fed funds, 2- and 10-year yields, M2, CPI, financial conditions, VIX, Nasdaq | **Needs a free API key that you create yourself.** Use ALFRED vintages so the model never sees macro data before it was published. FRED's SP500 series covers only the last 10 years, so use Nasdaq or yfinance for longer history. |

Source details and gotchas: `docs/research/data-sources.md`.

Everything is cached as Parquet with point-in-time timestamps.

### Phase 2: Time-series and macro analysis

- Stationarity checks (ADF/KPSS), returns vs. levels
- **ARIMA/SARIMAX** on BTC daily returns, with lagged macro inputs as exogenous variables (`lab research forecast`)
- **Lead tests**: the BTC equation of a VAR, as F-tests that each series (dollar, Nasdaq, VIX, 2y/10y yields, stablecoin supply) adds predictive power, with false-discovery correction (`lab research leads`)
- **GARCH** for volatility regimes, used for position sizing and as a "don't trade" filter (`lab research regime`)
- A hidden Markov model was dropped: hmmlearn has no Python 3.14 wheels, and GARCH volatility covers the risk-gate need.

**Picking the timeframe.** You asked for "the timeframe with the strongest signal". The lab treats that as an experiment, not a guess:

- **Candidates:** {5m, 15m, 1h, 4h, 1D} for entries, each paired with a higher timeframe for directional bias.
- **Data used:** training data only. The locked holdout is never touched.
- **How each is measured:** the same fixed method for every candidate. Score each detector and signal by its information coefficient (how well it predicts returns over the next N bars), and score the strategy by its walk-forward Sharpe after costs.
- **Overfitting guard:** every timeframe tried counts toward the trial total in §4. Picking the best of 5 is itself a form of overfitting that the Deflated Sharpe must pay for.

Libraries: `statsmodels`, `arch`, `scipy`, `pandas`, `numpy`.

**Findings (training data, 2015-2024; full tables in `docs/research/results/`):**

- **Timeframe:** ICT signals are statistically detectable on 5m to 1h bars, but their gross edge is under 3 bps per trade against an assumed 20 bps round-trip cost, so nothing on those timeframes survives costs. Slower timeframes have few events and little significance. 4h is the only timeframe with a significant signal that clears costs on paper (displacement, new fair value gaps); treat it as a lead for M6 to test with walk-forward and Deflated Sharpe, not as a result.
- **Macro leads:** no series leads BTC daily returns after correcting for the search (2y yields are the closest, q = 0.26).
- **Volatility:** a causal GARCH forecast ranks next-day absolute returns (rank correlation 0.23), so it is usable as a risk gate and for sizing, but not for direction.
- **ARIMA:** no skill over a zero forecast, with or without macro inputs.
- **Perpetual-market signals** (Binance funding, open interest, long/short ratios, taker flow, basis; `docs/research/results/derivs-signals.md`): none of seven pre-registered hypotheses survives correction on development data. The two most consistent (funding and basis contrarian, IC about 0.05) did not hold on validation (IC 0.017 and -0.010, net edge negative), so no derivatives agent was trained (`docs/research/results/derivs-confirmation.md`).
- **On-chain signals** (CoinMetrics MVRV, exchange flows and supply, active addresses, hash rate, fees; `docs/research/results/onchain-signals.md`): on development data only MVRV survives correction (q 0.011 at 4h), with the opposite sign to the contrarian hypothesis (it behaves like momentum). The two leads chosen by rule (MVRV at 48h, fees at 48h) did not hold on validation (IC 0.001 and -0.064), so no on-chain agent was trained (`docs/research/results/onchain-confirmation.md`). Macro event windows were not tested.
- **The acceptance bar** (`docs/research/acceptance-bar.md`): Deflated Sharpe 0.95 over two years needs a true Sharpe near 3.8, and the fold test rewards BTC beta, not skill. A two-stage bar is recommended for any new lineage.

### Phase 3: Strategy composition

- **Macro/time-series layer → regime bias:** long-only, short-only, or flat, plus a risk multiplier
- **ICT layer → entry trigger:** a sweep, then a market structure shift, then entry on a fair value gap or optimal-trade-entry retracement in the direction of the bias
- **Risk:** stop beyond the swept liquidity, targets at the opposing liquidity pool, volatility-scaled sizing

### Phase 4: Backtest and acceptance criteria

Event-driven backtester (or `vectorbt` for fast parameter sweeps) with fees, slippage, and funding costs.

Draft acceptance criteria, recorded in `agents/ict-crypto-bot/spec.yaml` (you set the final numbers):

- Out-of-sample Deflated Sharpe > 0.95 probability
- Max drawdown < 20%; ≥ 100 trades out of sample
- Beats BTC buy-and-hold on risk-adjusted return across ≥ 70% of walk-forward folds
- Probability of Backtest Overfitting < 0.2
- Ablation: removing the ICT layer *or* the macro layer must make results worse (proves each layer matters)

### Phase 5: Deployment

1. **Paper trading** with the lab's simulated broker on live US-venue prices for ≥ 4–8 weeks. The hourly launchd job only runs `lab paper run --account all`; live vs. backtest drift is checked by running `lab paper report` (and by the weekly snapshot task), not by a scheduled drift logger.
2. **Live trading only after your explicit approval.** API keys are kept in your secret store, never in the repo. Hard position and notional limits, plus a kill switch.

This plan builds software. It isn't investment advice. Whether to trade real money is your decision.

## 5b. Trading research: where it stands

The ICT training line was parked on 2026-10-14 and the research line was unparked the same day (see the update below). The ICT code, reports and ledgers stay; no more training budget goes to that line until something below changes.

**What was tried, all on development and validation data (the 2025 holdout was never read):**

| Idea | Outcome |
|---|---|
| ICT detectors on five timeframes | Detectable on 5m to 1h bars but under 3 bps gross against about 20 bps of costs; 4h displacement and fair value gaps cleared costs on paper only. |
| Macro leads (dollar, Nasdaq, VIX, yields, stablecoins) | No series leads BTC daily returns after correction. |
| Volatility regime (GARCH) and ARIMA | Volatility is forecastable and usable as a risk gate; direction is not (ARIMA has no skill). |
| Six trained trading agents (`ict-crypto-bot`, `ict-bot-liquidity`, `ict-bot-regime`, `ict-bot-tuned`, `ict-bot-v2`, `ict-bot-v3`) | Best Deflated Sharpe 0.44 against a 0.95 bar, then 0.43 against the relaxed 0.5 screen. Low-exposure, low-drawdown strategies with a real alpha t-stat near 2, but not separable from the luck of a 180-trial search. |
| Perpetual-market signals (funding, open interest, positioning, basis) | None survived correction; the two best leads failed on validation. |
| On-chain signals (MVRV, exchange flows, activity, hash rate, fees) | One development survivor with the wrong sign (momentum); both leads failed on validation. |

**Why:** a two-year validation window cannot certify a strategy with a true Sharpe near 1.5 at this trial count (`docs/research/acceptance-bar.md`: roughly 7.5 years needed at 170 trials). The ICT strategies are risk-managed, not better than buy and hold in the 2023-24 bull market.

**What would change the answer:**
- **More out-of-sample time.** Paper trading (M8) or a longer history; evidence grows with the square root of years.
- **Fewer, sharper hypotheses.** Ten independent trials instead of 170 cut the needed history roughly in half.
- **A genuinely new information source** confirmed on validation by the pre-registered workflow (`lab/research/signal_study.py`) before any agent is trained. Untested: macro event windows (about 70 CPI releases in development data, so only large effects are detectable), order-book or flow data, cross-asset signals.
- **Different goals**, such as a volatility-managed or hedged allocation judged on risk-adjusted return, not on beating buy and hold.

**Update, same day: research unparked with the one lever the simulations pointed to, few trials over a long history.** `lab research classical` fixes ten textbook long/flat rules in advance (SMA trend 50/100/200, momentum 30/90/180, volatility targeting, trend times volatility targeting) and runs them on 9.4 years of Coinbase daily BTC (2015-07 to 2024-12), charging all ten to the Deflated Sharpe. Result (`docs/research/results/classical-rules.md`):

- Buy and hold: Sharpe 1.23, CAGR 85%, max drawdown 84%.
- Trend filters add real risk-adjusted value after 10 bps per side of costs: `sma50` Sharpe 1.60 (alpha t 3.1 against buy and hold), `sma50+voltarget` Sharpe 1.79, drawdown 48%, alpha t 4.0 (beats buy and hold in 7 of 10 calendar years), `sma100+voltarget` Sharpe 1.49 with drawdown 36%, the only rule that clears all three bars (Deflated Sharpe at least 0.75, Sharpe at least buy and hold's, drawdown at most half of buy and hold's). Probability of backtest overfitting across the ten: 0.21.
- **Cautions.** The sample is about three market cycles dominated by one enormous bull run, so every long-biased rule looks good in absolute terms; the alpha t-statistics against buy and hold are the meaningful numbers. The volatility-targeted rules rebalance daily (about 1,700 trades), so costs and slippage matter more than in the backtest. Results are for one asset on one venue.
- **Holdout (run once, 2026-10-15, pre-registered in `docs/research/preregistration-classical-holdout.md`):** `sma100+voltarget` over 649 days from 2025-01-01 had Sharpe 0.39, CAGR +6.6% and maximum drawdown 25%, against buy and hold's Sharpe 0.08, CAGR -6.0% and drawdown 53% (`docs/research/results/classical-holdout.md`). All three pre-registered conditions held: positive holdout Sharpe, drawdown no worse than buy and hold's, pooled alpha t 2.72 (at least 2.0). The holdout alone has an alpha t of only 0.56, as expected for under two years of data; what it shows is that the rule kept its risk reduction and made money in a flat-to-down market. The holdout is now spent.
- **Stress tests** (`lab research classical-stress`, training data only, `docs/research/results/classical-stress.md`): the result survives higher costs (at 80 bps per side the Sharpe is still level with buy and hold's at 1.23 and the drawdown is 41% against 84%), sits in the middle of a smooth parameter surface (every nearby SMA window and volatility target has Sharpe 1.34 to 1.89 against buy and hold's 1.23), and a rebalance band of 10% cuts trades from 1,810 to 231 without hurting Sharpe (1.51). A 20-day block bootstrap says the drawdown reduction is certain (probability 1.00) but the Sharpe improvement is not: it beats buy and hold in 82% of resamples and its 90% interval for the difference runs from -0.19 to +0.65. In plain terms the rule reliably cuts risk, and probably, not certainly, improves risk-adjusted return. The band is a possible future version, not a change to the rule under paper test (the holdout is spent).
- **Portfolio study** (`lab research portfolio`, pre-registered in `docs/research/preregistration-portfolio.md` before it ran, pre-2025 data only, `docs/research/results/portfolio-study.md`): three candidates against `sma100+voltarget` over 2016-05 to 2024-12, with a fixed decision rule (bootstrap probability at least 0.80, drawdown no larger, Deflated Sharpe at least 0.75 at 13 trials). `btc+eth-ensemble` (half the capital each in BTC and ETH, trend signal averaged over SMA 50/100/150/200, volatility targeted) qualified: Sharpe 1.83 against 1.56, max drawdown 32% against 36%, bootstrap probability 0.92. Caveats: the 90% interval for the Sharpe difference still touches zero, BTC and ETH crash together, and the other two candidates did not qualify (`btc-ensemble` has a deeper drawdown; `btc+eth` a probability of 0.70). Its one-shot 2025+ holdout (pre-registered in `docs/research/preregistration-portfolio-holdout.md`, `docs/research/results/portfolio-holdout.md`) was then run once and confirmed: over 653 days the candidate had Sharpe 0.57 against 0.08 for a 50/50 BTC and ETH buy and hold, max drawdown 21% against 60%, and CAGR +10.3% against -9.8%; the incumbent over the same dates had Sharpe 0.34 and drawdown 25%. Pooled alpha t is 3.94 (holdout alone 0.93, too short to detect much). The holdout is now spent for this candidate. A holdout this short cannot say whether it truly beats the incumbent. What practitioners do is surveyed in `docs/research/daily-bots-survey.md`.
- **Improvements study** (`lab research improvements`, pre-registered in `docs/research/preregistration-improvements.md` before it ran, pre-2025 data only, `docs/research/results/improvements-study.md`): (A) at 25 and 50 bps per side the shadow candidate still beats the incumbent (Sharpe 1.78 and 1.69 against 1.50 and 1.41), so the ranking survives realistic retail fees; (B) paying the federal funds rate on uninvested capital would add only about 0.03 to 0.04 Sharpe and about 2 points of CAGR (an upper bound: a Coinbase USD balance does not earn it); (C, D) neither a breakout-plus-SMA signal (probability of beating the candidate 0.65) nor inverse-volatility weights (0.85, but a drawdown 0.04 points larger, which fails the fixed rule) qualified, so nothing changes. 15 trials counted.
- **Basket study** (`lab research basket`, pre-registered in `docs/research/preregistration-basket.md` before it ran, pre-2025 data only, `docs/research/results/basket-study.md`): a four-coin basket (BTC, ETH, LTC, BCH: the coins Coinbase supported by the end of 2017, chosen by a rule that avoids survivorship) with the same averaged-window rule did clearly worse than BTC+ETH over 2017-12 to 2024-12 (Sharpe 0.92 against 1.26, probability of beating it 0.01). LTC and BCH were weak on their own (Sharpe 0.29 and 0.41). Negative result; nothing changes. 16 trials counted.
- **Moments study** (`lab research moments`, pre-registered in `docs/research/preregistration-moments.md` before it ran, pre-2025 data only, `docs/research/results/moments-study.md`): six one-change variants of the shadow candidate, from the variance-forecastable and direction-not hypothesis (earlier GARCH and ARIMA reports): EWMA, HAR (Parkinson range) and GARCH volatility forecasts for the vol target, a skewness and kurtosis overlay, a PCA absorption-ratio overlay, and an AR(5) trend signal. None met the replacement rule. Only `har-vol` met the risk-reducer rule (volatility 0. **Withdrawn 2026-10-26:** that result came from two bad-tick bars in the high-low range; with the range clipped `har-vol` does not meet the rule (`docs/research/preregistration-audit-reruns.md`, trial 126).35x, drawdown 9% against 32%), but it is mostly de-risking: its Parkinson-based forecast is biased high and is the worst forecaster by QLIKE and rank correlation, and the candidate simply scaled to the same average exposure (0.32x) has a similar profile (Sharpe 1.83 against 1.96, drawdown 11% against 9%). EWMA and GARCH rank next-day volatility better than the 30-day estimate (rank correlation 0.56 and 0.58 against 0.50 on BTC) but did not improve the strategy. AR(5) has no out-of-sample skill (R-squared -0.4% BTC, -1.4% ETH) and the strategy built on it did clearly worse (Sharpe 1.08, drawdown 60%). Skewness and kurtosis do not predict the next week (rank correlation within 0.09 of zero). 22 trials counted.
- **Profit banking simulation** (`lab research banking`, pre-registered in `docs/research/preregistration-banking.md`, pre-2025 data only, `docs/research/results/banking-simulation.md`; accounting, no trials): moving part of the shadow candidate's quarterly gains to a bank balance earning the fed funds rate lowers final wealth substantially (from the first date, 66x with no banking against 37x banking 25% of gains above the high-water mark, 20x banking 50%, and 13x rebalancing to 50/50) and lowers the drawdown of total wealth (32% to 25%, 18% and 17%), but it does not protect the starting capital (the lowest multiple reached is unchanged); only a 50/50 rebalance, which tops the sleeve up after losses, improves the floor in the peak-start histories (0.80 to 0.89 from the 2017 peak). From the 2021 peak the three bank rules end level with no banking (1.69x to 1.71x). The start date matters more than the rule.
- **Time-series study** (`lab research timeseries`, pre-registered in `docs/research/preregistration-timeseries.md` before it ran, pre-2025 data only, `docs/research/results/timeseries-study.md`): four more one-change variants of the shadow candidate: a Kalman local-linear-trend slope, a two-regime Markov-switching variance filter, a Hurst-exponent filter and a BTC/ETH VAR lead-lag signal. None replaced the candidate. The Kalman slope (Sharpe 1.48, drawdown 50%) and the lead-lag signal (1.11, 65%) were clearly worse; the Hurst filter lowered volatility but also Sharpe (1.61). `markov-vol` met the risk-reducer rule (volatility 0.86x, drawdown 31%), but the candidate scaled to the same average exposure (0.87x) has the same Sharpe (1.83), so it is mostly holding less. Context: returns are almost serially uncorrelated (Ljung-Box p 0.03 for BTC and 0.003 for ETH) while squared returns are overwhelmingly dependent (p below 1e-15), the Hurst exponent is close to one half (0.52 BTC, 0.53 ETH), and ETH returns Granger-lead BTC (p 1e-5) though the lead-lag trading rule still failed. 26 trials counted.
- **Banking into STRC** (`lab research strc`, pre-registered in `docs/research/preregistration-strc.md` before the prices were fetched; `docs/research/results/strc-banking.md`; research notes in `docs/research/strc-notes.md`; not investment advice, no trials): STRC is Strategy Inc's variable-rate perpetual preferred (12% rate from July 2025), a B- rated Bitcoin-linked issuer; its price fell 25.5% (24% on total return) in the June 2026 Bitcoin low, with a daily return correlation to Bitcoin of about 0.4 (higher in stress). Over its 1.2-year history the shadow candidate's sleeve ended at 1.02x and rarely rose above its high-water mark, so only about 180 USD (bank-25) to 360 USD (bank-50) was ever banked and the destination barely matters; 1,000 USD put into STRC on day one would have become 1,216 (return 21.6%, drawdown 24%) against 1,047 in cash at the fed funds rate. The point of banking is protection, and STRC is a risk asset correlated with the sleeve, so it does not provide it. `lab data yahoo-daily SYMBOL` is a new (unofficial) data source.
- **STRC re-evaluated as the safe place** (the owner's assumption; `docs/research/preregistration-strc-core.md` written before the numbers; report `docs/research/results/strc-banking.md`; accounting, no trials, not advice): over STRC's 1.2-year history, with weights restored each quarter, `sleeve only` ended at 1.016x (drawdown 21%), `50/50 sleeve and cash` at 1.038x (9%), `50/50 sleeve and STRC` at 1.117x (18%), `25/75 sleeve and STRC` at 1.167x (19%) and `STRC only` at 1.216x (24%, Sharpe 0.70). So in this window STRC-heavy portfolios did best. That is 14 months of hindsight that includes a 24% STRC fall in June 2026; the assumption that STRC is safe is the owner's, and the evidence on it (B- parent, Bitcoin-linked, correlation with Bitcoin about 0.4 and higher in stress) is unchanged.
- **Ensemble study** (`lab research ensemble`, pre-registered in `docs/research/preregistration-ensemble.md` before any agent ran, pre-2025 data from 2018, `docs/research/results/ensemble-study.md`): four new signal agents (research rules with their own daily position, not builder-trained) and an entry rule for an equal-weight ensemble (Deflated Sharpe at 31 trials at least 0.75 and correlation with the candidate at most 0.85). `rotation` (all capital in the stronger of BTC and ETH) is 0.93 correlated with the candidate and had Sharpe 1.13; `macro-riskon` (long while the Nasdaq is above its 100-day average) had Sharpe 1.18 and DSR 0.63; `liquidity` (long while stablecoin supply grows) had 0.95; `dip-buy` (RSI(2) dips inside an uptrend) had Sharpe 0.04. The candidate had 1.29 on the same dates. **No agent met the entry rule, so no ensemble was built.** A descriptive mix of all five with equal weight, not a decision input, had Sharpe 1.18 with lower volatility (25% against 28%) and drawdown (30% against 32%) but lower CAGR (30% against 38%). 31 trials counted. (A bug in my RSI at the start of a series was found and fixed after the first run; the results did not change.) STRC stays a separate safe sleeve outside the ensemble, by the owner's choice.
- **Ensemble study, second batch** (`lab research ensemble-two`, pre-registered in `docs/research/preregistration-ensemble-two.md` before any agent ran, pre-2025 data from 2019-06, `docs/research/results/ensemble-two-study.md`): four more agents, same entry rule and decision, 36 trials counted. `dollar-weak` (long while the broad dollar index is below its 100-day average; Sharpe 1.44, DSR 0.90, correlation with the candidate 0.69) and `nfci-easing` (long while financial conditions are looser than their 52-week average; Sharpe 1.30, DSR 0.83, correlation 0.74, maximum drawdown 25%) earned a place; `vix-calm` (Sharpe 0.93, DSR 0.52) and `squeeze-breakout` (0.58) did not. The equal-weight ensemble of the candidate and those two had Sharpe 1.54 against 1.32, maximum drawdown 22% against 32%, volatility 0.85x, bootstrap probability 0.94 and Deflated Sharpe 0.93, so it meets both the replacement and the risk-reducer rules; the candidate scaled to the same average exposure (0.89x) has Sharpe 1.32 and drawdown 29%, so it is more than holding less. Cautions: the window is 5.6 years and macro filters change slowly (few independent observations); `nfci-easing` was flat for all of 2022, so much of its edge is one bear market that coincided with monetary tightening; the dollar series in the store starts in 2019; and the result is in-sample on pre-2025 data. The 2025+ holdout has not been read for either new agent, so a one-shot holdout of the two agents is possible and would be pre-registered first. Nothing becomes a paper account without the owner's go-ahead.
- **One-shot holdout of dollar-weak and nfci-easing** (`lab research ensemble-holdout`, pre-registered in `docs/research/preregistration-ensemble-holdout.md` before the code existed, `docs/research/results/ensemble-holdout.md`): over 653 days from 2025-01-01, `dollar-weak` was **confirmed** (Sharpe 1.06, maximum drawdown 34% against 60% for a 50/50 BTC and ETH buy and hold, CAGR +32%, pooled alpha t 3.13) and `nfci-easing` was **not** (Sharpe -0.31, drawdown 46%, CAGR -12%, pooled alpha t 1.38): as suspected, much of its in-sample edge was the single 2022 bear market. Because the pre-registered trigger needed both agents, **no third paper account was added**. For context, the candidate had Sharpe 0.57 and drawdown 21% on the same dates, and the equal-weight ensemble of the candidate and both agents had 0.53 and 25%, so it did not beat the candidate. The holdout is now spent for both agents. Whether to paper-trade `dollar-weak` (or a candidate-plus-`dollar-weak` mix, which was never pre-registered) is the owner's decision.
- **Diversifier sleeves** (`lab research diversifiers`, pre-registered in `docs/research/preregistration-diversifiers.md` before any sleeve ran; research notes `docs/research/diversifiers-notes.md`; pre-2025 data from 2019-06; `docs/research/results/diversifiers-study.md`): the owner asked for strategies that diversify, boost and hedge the crypto paper accounts. Three ETF sleeves from the literature (200-day trend with T-bills as the fallback): `defensive-trend` (gold and Treasuries), `faber-4` (equities, Treasuries, gold, commodities) and `managed-futures` (DBMF held). All three joined (positive Sharpe, weekly correlation with the crypto bucket 0.16, 0.26 and 0.15). The equal-weight ensemble of the bucket (the candidate and dollar-weak) and the three sleeves had Sharpe 1.51 (the bucket 1.50) with volatility 9% (26%), maximum drawdown 8% (32%) and CAGR 14% (42%), so it meets the risk-reducer rule and not the replacement rule: roughly the same risk-adjusted return at a third of the risk and a third of the growth. In 2022 it had Sharpe -0.47 against -1.85. Descriptive 50/50 mix of the bucket and the average of the sleeves: Sharpe 1.57, drawdown 17%, CAGR 23%. Cautions: 5.6 years, the sleeve choice was informed by a look at 2025-26 prices, hedges failed in some crashes, and ETF sleeves would need a pre-registered one-shot holdout before being paper-traded. 40 trials counted. A data bug found on the way: Yahoo's `range=max` quietly returns monthly bars for long histories, so `lab data yahoo-daily` now asks for an explicit period.
- **Diversifier sleeves holdout** (`lab research diversifiers-holdout`, spent; pre-registered in `docs/research/preregistration-diversifiers-holdout.md` before its code existed; `docs/research/results/diversifiers-holdout.md`): on 2025-01-01 to 2026-10-16 (654 days) all three sleeves are confirmed: Sharpe 1.29 (`defensive-trend`), 1.81 (`faber-4`), 1.52 (`managed-futures`), weekly correlation with the crypto bucket -0.05, 0.01 and 0.08. The ensemble check passes: Sharpe 1.76 against the bucket's 0.84, maximum drawdown 6.6% against 25.7%, CAGR 17.9% against 18.7%. The pre-registered consequence is a recommendation to the owner, not an automatic account. Caveat: the sleeve choice was informed by a look at 2025-26 prices, so this holdout is partly contaminated; one crash and under two years.
- **Third batch of signal agents** (`lab research ensemble-three`, pre-registered in `docs/research/preregistration-ensemble-three.md` before any agent ran; `docs/research/results/ensemble-three-study.md`): the owner asked for more macro filters, USDC and stablecoin liquidity, the Bitcoin and Ether ETFs and XRP. Ten agents, 51 trials counted: `real-yield-falling`, `fed-liquidity`, `m2-accelerating`, `curve-steepening`, `nasdaq-trend`, `usdc-growing`, `usdc-share`, `gbtc-premium`, `xrp-trend` and `three-coin`. Four joined on pre-2025 data (`m2-accelerating`, `curve-steepening`, `nasdaq-trend`, `usdc-share`), and their ensemble with the candidate met the replacement rule there (Sharpe 1.70 against 1.32, drawdown 23% against 32%, probability of beating 0.99). Not tested, by design: the spot ETFs (`IBIT`, `ETHA`) have under a year of pre-2025 history. A fetcher for USDC supply was added (`lab data defillama-usdc`).
- **Third batch holdout** (`lab research ensemble-three-holdout`, spent; pre-registered in `docs/research/preregistration-ensemble-three-holdout.md` before its code; `docs/research/results/ensemble-three-holdout.md`): on 2025-01-01 to 2026-10-16 the pre-2025 result did **not** hold. Holdout Sharpe: `m2-accelerating` 0.68, `curve-steepening` 0.06, `usdc-share` -0.01, `nasdaq-trend` -0.62 (drawdown 60%). Two agents met the pre-registered conditions (`m2-accelerating`, `curve-steepening`, the second only barely), but the ensemble of the candidate and those two had Sharpe 0.45 against the candidate's 0.55 and a larger drawdown (29% against 21%), so the ensemble check fails and nothing is recommended. The candidate and `dollar-weak` (holdout Sharpe 0.92) stay as they are. Lesson recorded: agents picked on pre-2025 data, even after counting 51 trials, mostly did not survive out of sample; the earlier decision to require a one-shot holdout before any paper account was right.
- **Diversifier ETF paper account** (`lab/paper/etf.py`, `lab paper run --account etf`): at the owner's go-ahead after the sleeves holdout, the three confirmed sleeves run as one simulated account (equal thirds, total-return bars, turnover costs of 10 bps per side, started 2026-10-18 with 10,000 USD). It is a fourth account next to the crypto three, not part of the crypto ensemble; evidence needs four to eight weeks like the others.
- **Hypothetical four-account report** (2026-10-18, `lab research hypothetical`, `lab/research/hypothetical.py`, `docs/research/results/hypothetical-ensemble.md`): the four paper accounts at 25% each, built from their backtests and shown next to buy and hold, with a fee-sensitivity table. Descriptive, not a forecast: it reads 2025+ data, which is spent for the crypto strategies, and the ETF sleeves were chosen after a look at 2025-26 prices.
- **ETF forward test pre-registered** (2026-10-18, `docs/research/preregistration-etf-forward.md`): an `etf-activity` agent (long BTC and ETH while the combined IBIT and ETHA dollar volume is rising) fixed in advance from the literature, because the spot ETFs have too little pre-2025 history to develop on. It is evaluated only on 2026-10-19 to 2027-04-18, one trial, with the evaluation scheduled for 2027-04-19. Neither outcome adds a paper account by itself.
- **Prop-firm track** (from 2026-10-18): the end goal is now funded prop-firm accounts. That track lives in `docs/PLAN-prop.md`: the challenge simulator (`lab research prop`), the floor-sizer and daily-guard layers (`lab research prop-layers`), and its own milestones.
- **Next:** the prop-firm track (`docs/PLAN-prop.md`: P3 short side, mock evaluations on the paper accounts, the pilot plan), while the four paper accounts accumulate four to eight weeks of evidence.

The 2025 holdout has been spent five times, each one-shot and pre-registered: the classical rule `sma100+voltarget`, `btc+eth-ensemble`, `dollar-weak` and `nfci-easing` together, the three diversifier sleeves, and the four ensemble-three joiners. Every run is recorded in `docs/research/holdout-records.jsonl`. It cannot be used again for those rules or for any rule tuned after seeing it.

## 6. Milestones

| # | Milestone | Done when |
|---|---|---|
| M1 ✅ | Lab skeleton | `lab eval` runs a trivial agent end-to-end; ledger, eval lock, isolation, budgets; CI + 100% coverage |
| M2 ✅ | Training loop | `train-agent` skill improves a toy agent to its criteria, with an evaluator/builder split enforced. Passed 2026-10-11: hello-agent went 0.6 → 1.0 in one round, and the red-team passed it. |
| M3 ✅ | Data layer | Point-in-time crypto + macro Parquet cache, with tests for look-ahead bias. Hourly recorder for the series that can't be backfilled. |
| M4 ✅ | ICT detectors | All Phase 0 detectors implemented, unit-tested, and proven causal (truncation invariance); rules in `docs/research/ict-definitions.md` |
| M5 ✅ | Time-series layer | Training-data reports in `docs/research/results/`: timeframe scan, macro leads (F-tests), causal GARCH regime filter, walk-forward ARIMA. Findings below. |
| M6 ✅ | Backtest + criteria | Bar engine with costs and a causality check, PSR/DSR/MinTRL, CSCV PBO, purged CV/CPCV, development/validation/holdout split. Baseline in `docs/research/results/baseline-backtest.md`. |
| M7 ◐ | Train the bot | Training loop against the criteria; findings report. First run done (8 trials, DSR 0.44 vs 0.95 required, not promoted): `docs/research/results/ict-bot-training.md`. Final acceptance is built (family-wide Deflated Sharpe, PBO, ablations, one-shot holdout); a swarm of three clones (liquidity, regime, tuned) a fifth agent under the two-stage bar (`ict-bot-v2`) and an ensemble of the lineage's strategies (`ict-bot-v3`) also ran; nothing passed, so the holdout was not run (`docs/research/results/swarm-findings.md`). |
| M8 ✅ | Paper deploy | Four simulated-broker accounts, run hourly by launchd (`lab paper run --account all`), each with a drift report against its backtest: the incumbent `sma100+voltarget` on BTC (from 2026-10-15), the shadow `btc+eth-ensemble` (from 2026-10-16), `dollar-weak` (from 2026-10-16), and `diversifier-etf` (three ETF sleeves on Yahoo end-of-day bars, from 2026-10-18). Four to eight weeks of evidence before real money is discussed. |
| M9 ✅ | Clone/swarm generalization | `report-reader`, a research-companion agent unrelated to trading, trained with the same lab: 0.108 to 0.973 exact match, then 1.0 in the `report-reader-v2` clone; both red-team passed and promoted. A third, `data-checker`, went 0.326 to 1.0 in one round: `docs/research/results/data-checker-training.md`. A fourth, `test-writer`, went 0.386 to 0.971: `docs/research/results/test-writer-training.md`. A fifth, `ledger-auditor`, went 0.409 to 1.0: `docs/research/results/ledger-auditor-training.md`. A sixth, `program-repair`, went 0.333 to 0.978: `docs/research/results/program-repair-training.md`. A seventh, `regex-synth`, went 0.0 to 1.0 solve rate: `docs/research/results/regex-synth-training.md`. An eighth, `datetime-extractor`, went 0.17 to 0.95 F1: `docs/research/results/datetime-extractor-training.md`. See `docs/research/results/report-reader-training.md`. |

## 7. Decisions

| Decision | Choice |
|---|---|
| Claude plan | Pro: at most 5 agents at once, conservative training budgets (§2) |
| Traded instruments | BTC, ETH and the three diversifier ETF sleeves, all simulated in the paper accounts (BTC only at first); other coins used only as model inputs |
| Timeframe | Chosen by the timeframe scan in Phase 2, using training data only |
| Data | Free sources only (Binance public archive, Coinbase and Yahoo Finance through direct REST calls in `lab/data/coinbase.py` and `lab/data/yahoo.py`, DefiLlama, CoinMetrics, CoinGecko, FRED/ALFRED); no `ccxt`, no `yfinance` |
| Compute | Mac for interactive work and heavy backtests; cloud sessions for scheduled training and paper-trading monitoring |
| Location | US. Binance/Bybit/OKX can't be used for trading or live APIs. Binance's archive is used for history only. |
| Paper trading | The lab's own simulated broker: the crypto accounts on live Coinbase prices, the ETF account on Yahoo end-of-day total-return bars. Doesn't depend on any exchange test account. |
| Acceptance bar | Two-stage (docs/research/acceptance-bar.md): in-loop screen on validation, then certification on pooled validation plus holdout evidence. |
| Exchanges | **#1 Coinbase**: live data, paper trading, live trading (spot + CFTC-regulated perpetual-style futures; verify products and funding rules at M8). **#2 Binance**: historical archive + Binance.US spot data. |
