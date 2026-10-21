# Pre-registration: optimising the attempt, not the strategy (trials 86 to 92)

Written and committed **before** any of these results was computed. Date: 2026-10-20. The corrected allocator says a prop attempt is worth about break-even, and the gate's lower volatility did not raise the pass rate. Two things have never been tested: using a different strategy in each stage of an attempt, and choosing *when* to start one. Confidence intervals are also missing, since the figures rest on about seven independent years.

## What is held fixed

The paths are those of `lab research gate-prop` (`docs/research/preregistration-gate-next.md`): the equal-vote swarm (`swarm-4`) and `gate-trailing` over 2021-01 to the latest day, costs at 30 bps per side, Binance funding, hourly lows for the cap and floor, the P2 sizer and daily guard with the hourly fill. The 2025+ days are read, as every prop report reads them; the confirmation of these policies is a pilot or a forward test, not this report. Firms are scored on their own rule shapes by the allocator's corrected formula: **HyroTrader and Velotrade at $50k**, the two firms that are eligible (verified, no clock, static floor, automation allowed).

## Trials

1. **Stage policies (trials 86 to 91).** The challenge phases use strategy C at its size and the funded year uses strategy F at its size, on the same calendar. C is one of `swarm-4` at its largest unlevered size (1.33 of the strategy) or `gate-trailing` at 2.0; F is `gate-trailing` at 1.0, 1.5 or 2.0. Six combinations. The three policies that hold one strategy and size throughout (`swarm-4` at 1.0, `gate-trailing` at 1.0 and at 2.0) are the baselines and are not trials.
2. **Regime-timed starts (trial 92).** An attempt may start only on days when the 60-day BTC return, known at the previous close, is positive (the two "trend up" contexts of `lab research threads`). Applied to the best stage policy.

## Judgement

For each policy and firm: P(pass within a year), P(survive the funded year), net yearly income, and value per attempt (pass chance x survival x net income x size x split minus the fee), with the pass rate also reported by the context of the start day.

**Confidence intervals** come from a circular block bootstrap of the *days* (blocks of 30, 100 resamples, the same resamples for every policy so they are paired): value per attempt for each policy, its 5th to 95th percentile, and the share of resamples in which it beats the best baseline.

A policy is **adopted for the pilot plan** (the sizing and timing written into `docs/PLAN-pilot.md`) only if, at *both* firms, its point value beats the best baseline's by at least $100 **and** it beats the best baseline in at least 80% of the bootstrap resamples. If none qualifies, the pilot plan keeps a single strategy and size. Adoption is a plan, not a confirmation: the 2025+ days were read, and the policies are tested on the same history they were chosen on, so only a pilot or forward data confirm them.

## What this cannot show

Seven years and three regimes. The staging idea can raise the pass rate by taking more risk exactly when the firm bears the downside, which is the intent, but it can also raise the breach rate; the funded-year survival is therefore part of the value, not optional. Regime-timed starts halve the number of starts and so double the noise, which the bootstrap is there to show.
