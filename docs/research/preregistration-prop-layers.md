# Pre-registration: the floor-aware sizer and the intraday guard (milestone P2)

Written and committed on 2026-10-18, **before** either layer was run. Follows `docs/research/preregistration-prop-simulator.md`, whose first run showed that short time limits and trailing floors are what the current strategies fail on. The owner's decision after that run: **target firms with no time limit and a static floor**; the whole family is still reported, but decisions are made on the sub-family of no-clock, static-floor shapes (32 of the 192 cells; first written as 48, an arithmetic slip corrected before the run).

## The two layers (execution rules, not signals; two trials, total 55)

Both act on a strategy's daily position after the signal has been formed and use only information available at the time.

1. **`floor-sizer`.** On each day the base position (the strategy's own, at the pre-registered size) is multiplied by `min(1, d_t / d_0)`, where `d_t` is the distance from the account's equity to the evaluation's floor at the start of the day and `d_0` is that distance at the start of the phase (for a trailing floor the distance uses the trailing floor). It is also capped so that a three-standard-deviation one-day loss stays inside the daily cap: the position is at most `cap / (3 σ_t)` times the position that produced the strategy's own returns, with `σ_t` the 20-day realised volatility of the strategy's daily returns at the chosen size. CPPI-style sizing with one fixed shape; nothing is fitted.
2. **`daily-guard`.** When the day's intraday loss reaches **60% of the daily cap**, the position is flattened and stays flat until the next daily reset. In the simulation the day's return is then `−0.6 × cap − 10 bps` (the flatten fill) and the intraday worst is the same value; the next day resumes the strategy's position. The fraction is fixed.

Both layers are applied to the strategies' paths inside the challenge simulator (the layers depend on the cell's cap and floor, as a trader's own rules would on a given account); they are run for the same strategies, sizes and cost levels as the first run.

## Decision (fixed now)

A layer is **adopted** for the pilot plan only if, on the decision sub-family (no clock, static floor) at 30 bps per side and the strategy's pre-registered size: the 25th-percentile probability that a funded account survives a year **rises**, and the 25th-percentile pass rate **does not fall by more than 0.02**. The two layers together are judged the same way. Whatever is adopted is reported to the owner; nothing changes in the paper accounts without the owner's go-ahead. The whole family's figures are shown next to the sub-family's.

## What this cannot show

The sizer shrinks positions after losses, so it lengthens the time to the target; under a time limit it can only hurt, which is why the decision is made on the no-clock sub-family. The guard is simulated on hourly closes, so a gap through the trigger level is not modelled, and flatten fills in a fast market cost more than 10 bps. Neither layer adds return; both trade return for survival, and the decision rule says how much return may be given up.
