# Pre-registration: volatility-normalised memory scores (trials 162 and 163)

Written and committed 2026-10-27 **before** the variants were run. The audit (`rejected-revisit.md`) noted that the memory swarm (`preregistration-memory.md`, trials 79 and 80) accumulates each agent's raw daily gain over the equal mix, so a high-volatility agent (a crypto rule) dominates the memory of a low-volatility one (an ETF sleeve) regardless of skill. The gate's trailing score is already a Sharpe-style ratio (mean over standard deviation inside each cluster), so it is not re-tested; the flaw is the memory's.

## The variants (fixed now)

Identical to `memory-global` and `memory-context` (half-life 90 days, softmax temperature 0.5, half equal and half tilted, 365 warm-up days, 30 days to trust a context, 5 bps per unit of weight change, pre-2025 data, the same evaluation window) except that each day's gain of agent *j* over the equal mix is **divided by that agent's standard deviation over its previous 60 daily returns** (at least 20 observations; before that its gain counts as zero). The scale uses only returns before the day, so nothing looks ahead. Two trials: **162 (`memory-global-vn`) and 163 (`memory-context-vn`)**. The 60-day window is fixed here.

## Decision (fixed now)

The same rule as the memory study: each variant is compared with `gate-trailing` (the base) and with the equal-vote swarm under the replacement rule (P(Sharpe higher) at least 0.80, drawdown no larger, Deflated Sharpe at least 0.75) and the risk-reducer rule, with Deflated Sharpe at **87 trials** (the gate family's count through trial 85 plus these two). The original memory variants are reported alongside. A variant that meets a rule is a forward-test candidate only: the 2025+ data is spent for gate variants, and nothing changes in an account.

## What this cannot show

The memory variants landed close to the equal mix of every agent, and normalisation only changes the tilt of a half-equal blend; the expected outcome is a result close to the original. Four years of evaluation days cannot separate small differences.
