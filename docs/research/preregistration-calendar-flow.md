# Pre-registration: calendar and flow regularities on BTC and ETH hourly bars (trials 164 to 175)

Written and committed 2026-10-29 **before** any rule was run. Candidate 1 of `docs/research/new-return-sources.md`: a return source driven by *who trades when* rather than by trend, so that it could be independent of the crypto trend agents (pairwise correlation 0.5 to 0.9, rising in crashes). At most 12 rules, fixed here. **The 2025+ data is not read.**

## Data and window

Binance spot hourly bars for `BTCUSDT` and `ETHUSDT` (`binance/spot/klines/<SYMBOL>/1h`, from 2017-08-17), cut on `available_at` before 2025-01-01 (`split.training`). Evaluation window **2018-01-01 to 2024-12-31** (seven years, so that the first months of a thin market are left out; the cut is by date, not by any result). Decisions at each hour's close, fills at the next hour's open, **5 bps fee plus 5 bps slippage a side** (the engine's base, the same as every study). No funding: these are spot schedules. Returns are summed into UTC days for the comparisons with the daily candidate (`btc+eth-ensemble`, `ensemble_rule` on each coin's daily bars resampled from the same hourly bars, as in `lab/research/ict_revisit.py`).

## The twelve rules (fixed now; six schedules on each of BTC and ETH)

Every rule is **long 1.0 of the capital inside its window and flat outside it**; nothing is sized, filtered or tuned. Hours are UTC. The window is known in advance from the clock alone, so every rule is causal by construction.

| # | schedule | long when | hypothesis |
|---|---|---|---|
| 1 | weekend | from Saturday 00:00 to Monday 00:00 | thin weekend liquidity carries a drift |
| 2 | turn of month | the last two calendar days of a month and the first calendar day of the next | month-end flows and rebalancing |
| 3 | US session | weekdays 13:00 to 21:00 | US equity-hours participation |
| 4 | Asia session | every day 00:00 to 08:00 | Asian-hours participation |
| 5 | before funding | the two hours before each perpetual funding settlement (06:00-08:00, 14:00-16:00, 22:00-00:00) | positioning ahead of settlement moves spot |
| 6 | after funding | the two hours after each settlement (00:00-02:00, 08:00-10:00, 16:00-18:00) | unwinding after settlement moves spot |

Rules 1-6 on BTC are trials **164 to 169**, on ETH **170 to 175**. The funding hours are Binance's (00:00, 08:00, 16:00 UTC); the schedule is used from 2018 although funding data starts in 2020, because the clock, not the data, defines it.

## Decision (fixed now)

A rule **joins** (becomes a forward-test candidate, one more equal vote in the swarm paper account only after its own one-shot holdout) only if all hold over the evaluation window at 10 bps a side:

1. its daily mean return is above zero with a **Romano-Wolf adjusted p below 0.05** within the family of 12 (`lab.research.multiple_testing.romano_wolf`, 10-day blocks, 2,000 resamples, seed 20261023);
2. its Deflated Sharpe is at least **0.75** with the trial count **175** (every research trial so far plus these twelve) and the trial variance floored at 1/T, measured over the twelve rules' daily Sharpes;
3. the correlation of its daily returns with the candidate's is at most **0.85**;
4. its Sharpe at **20 bps a side** is still above zero (hourly schedules trade often, so the cost assumption decides more than the signal).

No other number can promote a rule. Also reported, descriptive: round trips per year, the break-even cost per side (the cost at which the mean return is zero), buy and hold of the same coin over the window, the same table at 2 bps a side (a maker rebate world, not available to the lab) and the Sharpe by calendar year.

## After the study

A joiner gets a one-shot 2025+ holdout under holdout rule v2 (`preregistration-holdout-rule-v2.md`, `lab.research.holdout_rule.claim` first), pre-registered separately before it is coded, and only after the owner agrees. Nothing is added to an account on development evidence.

## What this cannot show

Calendar effects are small, unstable and widely known; the ones that existed in 2018-2021 may have been arbitraged away, and seven years is few month-ends (84) and few weekends (365). A schedule that trades every day pays about 20 bps of round trip per day, which is 50 points a year, so a pass needs a large and steady drift; the realistic outcome is "none join", and that closes candidate 1 of the return-sources note.
