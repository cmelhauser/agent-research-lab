# Pre-registration: the analog agents and the long-history swarm check

Written and committed **before** any analog result or long-history swarm result was computed. Date: 2026-10-20. The owner asked for (1) the largest training set the free sources offer, with the agents able to use it, (2) an analog agent that predicts from similar past situations, and (3) a way to verify the swarm on a longer dataset. Only data downloads (`scripts/backfill-intraday.sh`) happened before this was written; no return was computed. **The 2025+ holdout is not read by anything here.**

## Data

`scripts/backfill-intraday.sh` fetches 5-minute, 15-minute and hourly bars as far back as each source goes: Binance spot for BTC and ETH from 2017-08, XRP from 2018-05, SOL from 2020-08; Binance USD-M hourly for ETH; Coinbase for BTC from 2015-07, ETH from 2016-05, SOL from 2021-06. The union of the time frames therefore starts in 2015-07 (Coinbase BTC), with ETH hourly from 2016-05 (Coinbase) or 2017-08 (Binance). Macro and ETF series are daily at best and keep their own start dates. Agents reach the intraday bars only through `lab.research.dev` (`dev_intraday`), which cuts at the validation start like `dev_bars`; the research modules use `split.training` (before 2025).

## The analog agents (trials 70 and 71)

An analog agent finds the past situations most like today's and predicts that what followed them will follow today. Both variants use the same method with fixed parameters:

- The **feature** is the last W returns, each divided by the standard deviation of that window (so it describes the shape, not the volatility).
- The **library** is every earlier window whose forward return is already fully known at the decision time: a window ending at bar j is usable at bar i only if j + H <= i.
- The **prediction** is the mean, over the K nearest windows by Euclidean distance, of the forward H-bar log return divided by that window's standard deviation.
- The **position** is long, with the candidate's 40% volatility-target exposure, while the prediction is positive, and flat otherwise. Decisions at the close, fills at the next open, 5 bps fee plus 5 bps slippage, BTC and ETH half each, exactly as the candidate.

1. `analog-daily` (trial 70): W = 20 daily returns, H = 5 days, K = 30, Coinbase daily bars; no decision until 500 windows are in the library.
2. `analog-hourly` (trial 71): W = 72 hourly returns (the last three days), H = 24 hours, K = 100, Binance hourly bars (BTCUSDT and ETHUSDT, library of one window per hour); decided once a day at the daily close; no decision until 5,000 windows are in the library.

An ensemble of the entry-rule winners with the candidate is trial 72. The Deflated Sharpe counts **72 trials**. The evaluation window is 2019-06-01 to 2024-12-31, the same as the earlier ensemble studies, so rows are comparable; the earlier history only feeds the libraries.

Decision rules (the existing ones, unchanged): an agent joins if its Deflated Sharpe at 72 trials is at least 0.75 and its correlation with the candidate at most 0.85; the candidate plus joiners is judged by the replacement and risk-reducer rules of `lab/research/ensemble.py`. A joiner needs its own one-shot holdout pre-registration before it can become a paper account. Causality is enforced by tests (truncation invariance, and a rewrite of the future must not change any earlier position).

## The long-history swarm check (no new trials)

The swarm's rules are the incumbent, the shadow candidate, `dollar-weak` and the ETF sleeves, voted equally. To verify it on more history than the paper accounts and the first simulator runs covered:

1. The **crypto swarm** (the first three members, equal votes) is run through the challenge simulator from **2017-09-01**, the date ETH hourly bars start, instead of 2019-06-01, with the P2 sizer and the daily guard, at the decision cost level (30 bps) and sizes 0.5, 0.75 and 1.0. Binance funding exists from 2020; before it, the 2020-24 mean daily funding rate of each coin is charged on days it was held, so unknown funding is charged, not ignored.
2. The **full swarm** (all four members) is run from 2019-06-01, the first date the managed-futures ETF exists, with its ETF part treated as having no intraday move.
3. For each, the report shows the weak-quartile figures over the owner's 32-cell sub-family, one typical shape in detail, and the pass rate **by the calendar year in which the attempt starts**, so that dependence on the regime is visible instead of averaged away.

Verification means: do the pass and survival figures of the 2019-06 window hold, fall, or rise when two more years (including the 2018 crash) are added? No parameter is tuned on the result, and the swarm's rules, weights and layers do not change.

## What this cannot show

The analog method has hyperparameters (W, H, K) fixed here from convention, not tuned; a failure does not rule out other settings, and trying them would be new trials. Crypto's history has few distinct regimes, so close analogs are often the same few episodes. The long-history check adds about two years and one crash to an already regime-dependent sample.
