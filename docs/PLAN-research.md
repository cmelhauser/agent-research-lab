# Research plan: teasing signal out of crypto noise

Written 2026-10-19 from a parallel survey of eight dimensions (time-series models; harmonic, spectral and cycle analysis; multivariate and cross-asset structure; machine learning; new crypto data; macro data; open-source repositories and practitioner reports; validation methodology), each hypothesis then handed to a skeptic to refute on evidence and on feasibility, and a critic asked what the sweep missed. Sources are in `docs/research/signal-survey.md` (the sweep's raw output). This document is the hand-off to whoever builds next, including a cheaper model: it names the data to fetch, the method, the pre-registration text to write, the bar, the trial it costs, and how each candidate runs through the lab's agent machinery. It replaces nothing in `docs/PLAN.md` or `docs/PLAN-prop.md`; it is the research program those plans now wait on.

## 1. What the evidence says (the short version)

1. **Variance is forecastable; direction barely is.** Intraday realised-variance models (HAR, HARQ, Realized-GARCH on 5-minute bars) beat daily-return GARCH out of sample by 15-25% in QLIKE, independently replicated for BTC and ETH; calendar periodicity in volatility (weekend low, US hours and funding times high) is replicated and has strengthened since the spot ETFs; option-implied volatility helps at 7-15 day horizons. None of this has produced a higher Sharpe anywhere, in the lab's own tests or in public code; the value is fewer and smaller daily losses, which is exactly what a prop-firm evaluation prices.
2. **Daily directional predictability for BTC is near zero.** Out-of-sample R-squared of 0-3% at best, directional accuracy 50-57%, nothing at hourly frequency, and the one systematic review (23 tier-1 studies) finds no model beating a naive forecast at 1-6 month horizons. Tree ensembles on engineered features are the consistent winners where ML wins at all; deep sequence models and zero-shot foundation models have negative skill on daily returns.
3. **What is left of return predictability is weekly and cross-sectional.** Weekly BTC autocorrelation at 1-4 week lags (in-sample R-squared 0.03-0.05, 2011-2018); a multi-horizon trend factor across the 50-100 largest coins (JFQA 2025: 3.4% a week long-short, Sharpe 1.3, 2015-2022) and size and 1-4 week momentum premia (JF 2022), all weaker after 2020 and contested by a 2026 net-of-cost replication on perpetuals that finds the weekly momentum spread about zero after costs.
4. **Carry is a real source of return and it is compressing.** Long spot, short perpetual earned funding at an annualised Sharpe above 4 in 2020-2024 and turned negative in 2025; funding differentials between coins have been small since 2022.
5. **Macro predicts crypto volatility, not direction.** CPI and FOMC days carry 25-35% higher realised volatility with zero mean difference; the sign of the monetary-policy response flipped around 2020; slow macro states (dollar, rates, M2, Fed assets, NFCI, VIX, Nasdaq) have already been tested here with first-release timing and failed. Credit-spread widening as an asymmetric exit is the one untested peer-reviewed macro family.
6. **New data that is free, point in time and evidenced is short:** CFTC Commitments of Traders in CME bitcoin futures (weekly since 2018), Deribit's DVOL index (daily since 2021-03), spot taker order imbalance (already inside the Binance klines the lab stores), and spot-ETF flows (since 2024-01, too short to test yet; record now). Order books, liquidations, exchange reserves and social data have no free point-in-time history; fear-and-greed, Google Trends and hash ribbons have weak or negative evidence.
7. **The binding constraint is sample length, not statistics.** Minimum backtest length at the lab's trial count and a Sharpe of 1 is about 10 years, against 9.4 pre-holdout years; a Sharpe of 0.75 over 9.4 years is t of 2.3. Every new daily-horizon rule starts behind that line. Weekly rules with few parameters, risk reducers judged on tail metrics, and structural look-ahead exclusion (truncation tests, hash-locked evals, the guard) are what the methodology literature says survive; DSR and PBO are necessary and not sufficient.
8. **Look-ahead is the dominant error in the harmonic and ML literature.** Two-sided wavelets, EMD, SSA, HP and Butterworth filters, full-sample scaling and PCA all repaint; the only boundary-safe multiresolution transform is the Haar a trous, and it is a re-weighted moving-average blend. Reported 95%+ accuracies from decomposition-plus-LSTM papers are artefacts.

## 2. Principles for this program

* **Pre-register before running; count every trial.** 57 trials are spent; P7 reserves 62-64 (its pre-registration stands; its three candidates are folded into track 5 below). This program is budgeted at **14 new trials** (65-78) across phases 1-3; a trial is one pre-registered configuration, and every variant, lookback, threshold or hyperparameter set is another trial. Clones of an agent are trials in its family.
* **Two kinds of bar.** Return hypotheses face the existing bar: Deflated Sharpe at least 0.75 at the running trial count, drawdown and bootstrap rules as in the earlier studies, then a one-shot holdout. Sizing and risk hypotheses are judged on the metrics they claim: QLIKE against the current estimator, the frequency of daily losses beyond 2% and 3%, volatility of realised volatility, and the scaled-exposure diagnostic (a risk reducer must beat the same rule held at the same average exposure); their prop-firm value is scored by the corrected challenge simulator (`lab research prop`) on the decision sub-family.
* **Weekly cadence is allowed and preferred.** Turnover and funding sank the daily rules in the prop simulation; weekly decisions cut both by about 80%. Where a hypothesis is stated weekly, test it weekly only.
* **Point in time or not at all.** A series whose availability time cannot be reconstructed is recorded forward from now by the hourly recorder and tested later, never backfilled and tested as if known.
* **Causal filters only.** Any decomposition or smoother goes through `assert_causal` and the truncation tests; the Haar a trous transform is the only admissible wavelet; HP, SSA, EMD and centred averages are not used.
* **Walk-forward first, CPCV for overfitting.** Add an expanding walk-forward (annual refits, no future data in any training set) as the estimator the acceptance gate reads for Sharpe and alpha; keep purged k-fold and CPCV for PBO and fold-win share; add a pure-noise canary (a strategy on shuffled returns must fail the gate).
* **Deflate honestly.** Compute the implied number of independent trials from the average pairwise correlation of the trials' validation returns and report it next to the raw count; use it only to deflate, never to justify more trials.

## 3. The candidates, by track

Status column: `survives` or `refuted` once the skeptic's verdict is in (`docs/research/signal-survey.md` holds the full verdicts); `pending` until then. Evidence grades are the survey's: replicated, peer-reviewed, single study, anecdotal.

### Track 1: variance forecasting and sizing (for the prop-firm fit; judged on tail metrics, not Sharpe)

| # | candidate | what is different from what the lab rejected | data | cost | status |
|---|---|---|---|---|---|
| 1.1 | **Intraday realised-variance HAR/HARQ** feeding the volatility target (1-day and 5-day forecasts; log-HAR with bias correction estimated in the training window) | the lab's HAR used Parkinson's daily range; this uses 5-minute RV, quarticity and semivariance; judged on QLIKE and daily-loss frequency, not Sharpe | Binance 5m BTCUSDT (stored), ETHUSDT 5m (backfill) | medium | survives on the statistical claim, refuted as a Sharpe claim: run it as a sizing tool with the tail-metric bar (1 trial) |
| 1.2 | **Calendar periodicity in volatility** (multiplicative day-of-week factors; hour-of-day for hourly sizing and the guard's trigger distance) | never tested here; deterministic, estimated on an expanding window; 2-harmonic Fourier form, one specification | Binance 1h and 5m (stored) | low | survives (narrow claim); 1 trial |
| 1.3 | Deribit DVOL as a 7-day variance regressor and a variance-risk-premium flag | new data; history from 2021-03 only | Deribit public API (record daily from now; backfill with candle timestamps) | medium | refuted as a standalone test (sample too short, trading claim unsupported); record the data, revisit in 2027 |
| 1.4 | Markov-switching GARCH 1-day VaR for daily-loss sizing | regime model for the cap, not the signal | daily closes | medium | refuted: evidence older and less independent than claimed, and the lab's own regime overlay equalled holding less; dropped |
| 1.5 | Statistical jump model regime overlay | | daily closes | low | refuted: single group, equities only, penalty selection is a search; dropped |
| 1.6 | Break-robust window averaging for the variance model | | 5m RV | low | refuted: published breaks use look-ahead dates, no out-of-sample support; dropped |
| 1.7 | BTC-ETH lower-tail copula as a joint-loss sizing constraint | risk only; judged on daily-loss frequency | daily closes | low | pending; low priority, fold into 1.1's tail metrics rather than a separate trial |

### Track 2: weekly return predictability on BTC and ETH (the existing bar, then a one-shot holdout)

| # | candidate | what is different | data | cost | status |
|---|---|---|---|---|---|
| 2.1 | **Short-lookback time-series momentum**, 2-week lookback, 1-week hold, decided Sunday 00:00 UTC, with the volatility target | the rejected TSMOM used 30/90/180-day lookbacks; the weekly autocorrelation is at 1-4 weeks (Liu-Tsyvinski) | Coinbase daily (stored) | low | pending; 1 trial |
| 2.2 | **CFTC COT positioning** (leveraged-funds net position share, 13-week z-score) as a weekly overlay on the trend rule | new data with a known release time (Tuesday positions, Friday 15:30 ET) | CFTC Socrata API (free; backfill with release-time availability) | low | pending; 1 trial; the 2024 ETF basis trade changed what "speculator" means, state it |
| 2.3 | **Spot taker order imbalance** (daily buyer minus seller volume over total, 1-7 day horizons) as a filter | the rejected derivatives family used the futures taker ratio from 2020-10; this is spot, from 2017, filter use | Binance spot klines (stored; `taker_buy_base_asset_volume`) | low | pending; 1 trial |
| 2.4 | **Release-calendar volatility overlay** (halve exposure on CPI, FOMC and NFP days and the day after FOMC) | deterministic calendar; a risk reducer judged on the worst-day share and the scaled-exposure diagnostic | FOMC and BLS schedules (static files) | low | pending; 1 trial |
| 2.5 | High-yield credit-spread widening as an asymmetric exit (20-day change in HY OAS above a fixed threshold goes flat) | change-based and one-sided, unlike the rejected NFCI and VIX level filters | FRED BAMLH0A0HYM2 (first release; note FRED's 3-year history limit from April 2026, so fetch now) | low | pending; 1 trial |
| 2.6 | Coinbase premium versus Binance USDT price, 20-day z-score | cheap closure of a popular claim | stored bars; USDT peg adjustment needed before 2021 | low | pending; 1 trial, low prior |
| 2.7 | Spot-ETF net flows, 5-day z-score | strongest new cross-asset lead (about 1.7 pp per $1B next day) but 240 development days | Farside or TFTC daily; record forward now with fetch timestamps | low | pending; not a development trial; a pre-registered forward test from 2027 |
| 2.8 | Post-FOMC monetary-surprise drift (first-release 2-year yield change on meeting days, 1-12 week horizon) | isolates meeting days, multi-week horizon | FRED DGS2 (stored), FOMC calendar | low | pending; at most 1 trial, low prior (about 10 informative events) |
| 2.9 | Session-aware execution timing (fill the daily rules at 13:00-15:00 UTC or 21:00-23:00 UTC instead of the next open) | changes fills only; needs an hourly fill path in the engine | hourly bars (stored) | medium | pending; 1 trial; sign flipped before 2020, so expect little |
| 2.10 | Execution-cost reduction (maker fills, clock-time execution) | engineering, not a hypothesis; measure fill rates on the paper accounts first | recorder tickers | medium | pending; no trial |

Dropped from this track after the sweep: CPI-surprise drift (absorbed within 30 minutes), turn-of-the-month bias (contradicted on 2019-2023), net-liquidity and global-M2 leads (level-on-level correlations, lag mining), news-based uncertainty indices (revised series, short vintages), large-cap-to-small-cap lead-lag (does not predict BTC or ETH), US-session equity return predicting overnight BTC (a few hundredths of correlation at best), expiry-calendar effects (tiny, venue-specific), clock-anchored order flow (an execution input worth 0.5 bp), halving-cycle phase (n = 4).

### Track 3: the cross-section (the strongest replicated return evidence; a separate project)

| # | candidate | notes | data | cost | status |
|---|---|---|---|---|---|
| 3.1 | **Multi-horizon trend factor (CTREND-style) over the 50-100 largest liquid coins**, weekly, long-only top quintile versus the market, 20-30 price and volume trend signals combined by a fixed elastic-net or LightGBM | needs a point-in-time universe (first-candle dates, delistings, lagged market caps); results are driven by 2017 and 2021; a 2026 net-of-cost replication finds the weekly momentum spread about zero on perpetuals; long-only crypto baskets have 60-80% drawdowns, so this is an idea source for the research lab, not a prop-firm strategy | CoinMetrics community daily prices and caps (hundreds of assets including delisted), Binance archive klines, Coinbase candles for execution | high | pending; 2 trials (the signal, and a size/2-week-momentum variant) only after tracks 1-2 |

### Track 4: machine learning (overlays on surviving rules; one configuration each)

| # | candidate | notes | cost | status |
|---|---|---|---|---|
| 4.1 | **Meta-labeling** on the trend rule: triple-barrier labels (profit-take and stop at k times realised volatility, 10-20 day vertical barrier), LightGBM secondary model, calibrated probability sizing; purged and embargoed CV at least the barrier horizon | expected to add no return; expected to shrink drawdowns and daily losses by skipping low-probability entries; ablation must show it beats the volatility target alone | medium | pending; 1 trial |
| 4.2 | Daily LightGBM return model on about 25 pre-registered price and volume features with a cost-aware trade threshold | daily OOS R-squared of 0-3% in the literature; survives 10 bps, not 30 | medium | pending; 1 trial at most, low prior, after 4.1 |
| 4.3 | Dynamic model averaging over the surviving signals (fixed forgetting factors) | cannot create signal where none exists; low | medium | pending; 0-1 trial |
| 4.4 | ML/HAR hybrid realised-variance forecast (LightGBM on hourly RV, calendar and cross-asset features) | the nonlinearity adds little over 1.1 plus 1.2; run only if 1.1 and 1.2 pass and the tail metric still has room | medium | pending; 0-1 trial |
| 4.5 | Time-series foundation models (Chronos, TimesFM, Moirai) zero-shot | a null benchmark, not a trial: expected skill about zero | low | run once as a benchmark, no trial |
| 4.6 | Hourly XGBoost with a cost-aware threshold | not significant after correction in the replication; do not run | | dropped |

### Track 5: carry and low-volatility candidates (P7, pre-registered in `docs/research/preregistration-carry.md`, trials 62-64)

`slow-trend` (10% volatility target, weekly), `pair-momentum` (dollar-neutral ETH/BTC relative momentum, weekly) and `funding-carry` (short the higher-funding coin, long the lower) stand as written. The sweep adds one candidate to pre-register separately: **funding carry harvested, not predicted** (long spot, short the perpetual whenever trailing 7-day funding exceeds a cost threshold), the historically largest Sharpe in crypto (above 4 in 2020-2024) and the clearest case of decay (negative in 2025). It needs a venue with both legs, so it is a paper-account candidate for the lab's own accounts, not a prop-firm strategy; 1 trial.

### Track 6: data acquisition (harness work, no trials)

| dataset | source | availability rule | why |
|---|---|---|---|
| ETHUSDT 5-minute klines, 2017-08 on | data.binance.vision archive (fetcher exists) | bar close | 1.1, 1.2 |
| Deribit DVOL, BTC and ETH, daily from 2021-03-24 | `public/get_volatility_index_data` (new fetcher; no key) | candle timestamp (computed live, never restated); record daily from now | 1.3 (later) |
| CFTC Traders in Financial Futures, CME bitcoin, weekly from 2018 | publicreporting.cftc.gov Socrata JSON (new fetcher; no key) | report date plus 3 days 20:30 UTC (Friday 15:30 ET release) | 2.2 |
| FRED BAMLH0A0HYM2 (HY OAS) | existing FRED fetcher, first releases | next business day | 2.5 |
| FOMC, CPI (BLS) and Employment Situation schedules, 2015-2027 | static CSV committed to `data/calendars/` from federalreserve.gov and bls.gov | known a year ahead | 2.4, 2.8 |
| Spot-ETF daily net flows | Farside table (new recorder step; store fetch time) | record forward; history flagged as backfill | 2.7 (2027) |
| Google Trends weekly interest | recorder only, if at all | record forward | low priority |

Not acquired: exchange reserves and on-chain flows (already rejected family; clusters relabelled retroactively), liquidations and order books (no free point-in-time history), Polymarket (one year, thin), social sentiment (no history), Deribit option order flow (uncertain history, volatility-only value).

### Track 7: validation upgrades (harness work, no trials)

1. Expanding walk-forward estimator in `lab/backtest/acceptance.py` next to the existing folds; CPCV kept for PBO.
2. A pure-noise canary in the test suite: a strategy on shuffled returns must fail the gate.
3. Implied-independent-trials report (`lab research trials`): average pairwise correlation of trial validation returns, the implied count, the deflated benchmark Sharpe at both counts.
4. Tail-metric evaluation for sizing agents (`lab/backtest/tails.py`): QLIKE against the incumbent estimator, daily-loss frequencies beyond 2% and 3% on hourly lows, volatility of realised volatility, the scaled-exposure diagnostic.
5. Sample-length warning printed by every report: MinBTL at the current trial count and the candidate's Sharpe.

## 4. How each candidate runs through the agent lab

The lab trains agents by iteration against hidden, hash-locked evals, with a builder that edits only `agents/<name>/{tools,skills,prompts,dev,notes}/`, an evaluator that writes and locks `evals/`, a red-team that reviews, an append-only ledger that counts every evaluation as a trial in the agent's family, and promotion as the owner's decision. This program uses that machinery as follows.

* **One agent package per candidate** (`agents/<name>/`), created with `lab clone` from a template for its kind: `trading-trend` (positions in [-1, 1] on daily or weekly bars, scored by `acceptance.evaluate`), `sizing` (a volatility or exposure multiplier, scored by the new tail-metric evaluator), `overlay` (a filter on an existing rule, scored by the risk-reducer rule), `cross-section` (weekly weights over a universe, scored by the long-only-versus-market bar). The template's `spec.yaml` carries the pre-registered goal, `primary_metric`, `acceptance` criteria and a `budget` equal to the trial allowance: a candidate budgeted at one trial gets `max_iterations: 1` plus the fix-up allowance; a two-trial candidate gets two rounds.
* **Harness before builders.** Data fetchers, point-in-time plumbing, the walk-forward estimator, the tail-metric evaluator, the universe reconstruction for track 3 and the hourly fill path for 2.9 are harness changes made by the main session (or the cheaper model) under the full gate, never inside a training run. A training run that needs a harness change stops and the change is proposed separately, as the skill says.
* **Development data for builders.** Builders cannot read `data/`; they get pre-2023 bars through `lab.research.dev`. Each new dataset a candidate needs (5-minute RV, COT, DVOL, HY OAS, calendars) is exposed there as a development-period slice with its `available_at` intact, so a builder can only ever see what was known before 2023-01-01. The validation period (2023-2024) is scored by the locked eval on every trial; the holdout (2025 on) is read once by `lab backtest holdout --confirm-one-shot`.
* **Teaching the builder.** `agents/<name>/notes/hypothesis.md` holds the pre-registration text (claim, method, data, bar, what the lab already rejected and why this is different), `dev/` holds public examples and a worked notebook on development data, and `skills/` holds the recipe (how to compute RV from 5-minute bars, how to join COT point in time, how to call the tail evaluator). The hidden `evals/` never appears in a builder prompt.
* **The evaluator writes the suite from the spec**, with a reference solution kept by the main session under `tests/fixtures/` (the evaluator can only write `evals/`); `lab lock-evals` records its hash before the first round; a corrected case means a re-lock with a note.
* **Rounds.** `/train-agent <name>` runs the builder, `lab check-diff`, the gate, `lab eval` and `lab train status` until the budget stops it; then the red-team review; then the owner decides `lab promote`. For sizing and overlay agents the eval is the tail-metric evaluator; for trading agents it is `acceptance.evaluate` with the walk-forward estimator.
* **After promotion.** A promoted trading or overlay agent is run once on the holdout by `lab backtest holdout`, scored by the challenge simulator (`lab research prop`) for its prop-firm fit, and only then considered for a paper account (the owner's word) and for the money plan. A promoted sizing agent is wired into the volatility target of the paper accounts' rules the same way.
* **Trial accounting.** Every `lab eval` adds to the family's count through the ledger lineage, on top of the 162 research trials the acceptance gate already assumes; the implied-independent-trials report (track 7) shows what that count means. Clones made to try a variant are trials; the program's 14-trial budget counts them.

## 5. Order, phases and decision gates

| phase | what | trials | gate to the next phase |
|---|---|---|---|
| 0 (harness) | track 6 fetchers (ETH 5m, COT, HY OAS, calendars; DVOL and ETF-flow recorders), track 7 items 1-5, the `sizing` and `overlay` agent templates and the tail evaluator | 0 | gate green; truncation tests on every new filter; one demo agent trained end to end on the toy |
| 1 (cheap, high prior) | 1.1 intraday-RV sizing, 1.2 calendar periodicity, 2.1 weekly TSMOM, 2.3 taker imbalance, 2.4 release-calendar overlay | 5 | each a pre-registered agent with its own bar; results reported with the scaled-exposure diagnostic and the simulator's prop fit |
| 2 (cheap, lower prior) | 2.2 COT overlay, 2.5 credit-spread exit, 2.6 Coinbase premium, 2.8 FOMC drift, 2.9 execution timing | 5 | same; anything that passes goes to a one-shot holdout |
| 3 (medium) | 4.1 meta-labeling, track 5's harvested carry (paper-account candidate), 4.5 foundation-model benchmark (no trial) | 2 | holdout for passers; the owner decides paper accounts |
| 4 (large, only if phases 1-3 leave budget and interest) | 3.1 cross-sectional trend factor with a point-in-time universe | 2 | its own pre-registration and holdout |

Decision gate after each phase: the owner reads the results and the remaining budget and chooses to continue, re-order or stop. No trial is run before its pre-registration is committed, and nothing is tuned on a spent holdout.

## 6. What this program cannot promise

Nine years of development data and one holdout do not reach the minimum backtest length for a Sharpe below 1 at the lab's trial count, so a candidate that "passes" is still only a few standard errors from the best of noise; the live paper and pilot accounts are the evidence that counts. Premia found in 2015-2021 have weakened since 2020 and carry has decayed to zero; decay is the base case. The prop-firm fit depends on daily-loss control, which track 1 addresses, and on reaching a target within a year, which none of these candidates promises. Nothing here is a strategy until it has passed its bar, its holdout and four weeks of paper trading.

## 7. Pending from the sweep

The skeptics' verdicts for tracks 2-5 and the completeness critic's gaps are being added to `docs/research/signal-survey.md` as the resumed sweep finishes; the status column above is updated from them, and any candidate the critic adds goes through the same pre-registration.
