# Pre-registration: the one-shot holdout of the BTC "longs crowded" filter

Written and committed 2026-10-27 **before** the holdout code was written or run. It follows holdout rule v2 (`docs/research/preregistration-holdout-rule-v2.md`). The owner approved spending this holdout on 2026-10-27.

## What is tested

One candidate, fixed now: **BTC longs crowded (daily)** from `docs/research/preregistration-derivs-filters.md` (trial list item 5): the averaged-trend-times-volatility-target rule on BTC daily bars (Binance spot), taken flat on any day when the previous UTC day's Binance account long/short ratio is more than 2 standard deviations above its trailing 90-day mean (at least 60 days of history). The weekly sibling is **not** tested (a second look would be a second test). Costs: 5 bps fee and 5 bps slippage a side, fills at the next open.

The data is every day from 2025-01-01 to the last day for which BTC spot bars, the metrics file and the perpetual data all exist. Positions are computed over the full history, so the 200-day rule and the 90-day z-score have their warm-up. The window was **not read** before this registration. The base rule's own 2025+ performance is known (the trend family's holdout is spent), but the filter's flags on those days were never computed.

## Decision (all on the holdout days alone)

The filter is **confirmed (v2)** only if all of these hold:

1. filtered Sharpe above 0 and CAGR above 0 after costs;
2. filtered Sharpe at least the base rule's;
3. filtered maximum drawdown no larger than the base rule's;
4. in a 20-day block bootstrap (2,000 resamples, seed 20261027) of the filtered returns, at least **80%** of resamples have a Sharpe above 0;
5. P(filtered Sharpe higher than the base's) at least **0.50** in the paired bootstrap (`lab.research.stress.bootstrap`);
6. the flag is on for at most 40% of the days.

If 2, 3 and 5 hold but 1 or 4 fails the label is **not rejected (v1)**; anything else is **rejected**. A confirmation would justify adding the filter to the BTC leg of the **paper** accounts for a forward test; it would not by itself change any account, and not a trade. A holdout of about 21 months can only detect a large effect, so "not rejected" is the likely good outcome.

## Bookkeeping

The study name is `derivs-holdout`. A "started" row is written to `docs/research/holdout-records.jsonl` **before** the computation and a result row after it; the command refuses to run if any row for the study exists, and needs `--confirm-one-shot`. The result is written to `docs/research/results/derivs-holdout.md`.
