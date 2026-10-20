# Pre-registration: the gate through the prop simulator, a deduplicated pool, a volatility-target overlay and a forward test

Written and committed **before** any of these results was computed. Date: 2026-10-20. After the gate holdout confirmed `gate-trailing` as a risk reducer, the owner asked for four follow-ups. **The 2025+ data is spent for this pool**, so the two new variants (trials 81 and 82) can be judged only on 2021-2024 and then tested forward, on the data that arrives after 2026-09-30.

## 1. The gate through the challenge simulator (descriptive, no trial)

`gate-trailing` run walk-forward over 2021-01-01 to the latest day (its holdout days included, because the simulator reports are descriptive and say so), turned into simulator paths:

- Daily returns: the gate's net returns, with the agents' costs raised from 10 to 30 bps per side by charging the extra 20 bps on each crypto agent's change in position (the ETF sleeves carry no position and keep their own costs).
- Hourly lows, closes and funding: the gate's total crypto exposure (the sum over agents of weight x position) split half BTC and half ETH, on the hourly bars and Binance funding used by every prop report. The ETF part has no intraday move.
- Layers: the P2 sizer and daily guard (hourly fill). Scored on the owner's 32-cell sub-family (weak quartile) and one typical shape, next to the equal-vote swarm built the same way, at sizes 0.5, 1.0, 1.5 and 2.0 **capped so total exposure never exceeds 1.0** (no leverage): the largest unlevered size is printed. The value per attempt for the eligible firms uses the allocator's corrected formula.

## 2. Deduplicated pool (trial 81)

`macro-riskon` and `nasdaq-trend` are the same rule, which gives it double weight. `gate-dedup` is `gate-trailing` on the pool with any agent whose daily returns equal an earlier agent's removed (the first copy is kept), everything else unchanged.

## 3. Volatility-target overlay (trial 82)

`gate-voltarget` is `gate-trailing` with its output scaled each day by min(1 / total exposure, 3, 0.15 / gate volatility), where the gate's volatility is the annualised standard deviation of its own net returns over the previous 20 days, known at the previous close (and 1 until 20 days exist). The cap on total exposure keeps the book unlevered. A change in the scale is charged 5 bps per unit of exposure traded.

Both variants are judged against `gate-trailing` on 2021-2024: a variant qualifies for forward testing only if its Sharpe is not lower than `gate-trailing`'s, its maximum drawdown is no more than 1.25 times `gate-trailing`'s, and its volatility is at most 0.9 times the equal-vote swarm's. Deflated Sharpe at 82 trials is printed but cannot decide, since nothing can be held out. Nothing is adopted on this evidence alone.

## 4. The forward test

`lab research gate-forward` reruns the pool and the walk-forward gate on all stored data and reports, for the days after 2026-09-30 only, `gate-trailing`, `gate-dedup`, `gate-voltarget`, the equal-vote swarm and the equal mix of all agents (Sharpe, volatility, drawdown, return, days). It prints "too few days" below 60 days. It is meant to be rerun monthly, after Binance publishes the month's archive (the hourly analog agent and the XRP agent depend on it); no decision is taken before 120 forward days, and the pre-registered comparison then is: does `gate-trailing` still have lower volatility and drawdown than the swarm without a lower Sharpe?

## What this cannot show

The prop-simulator figures for the gate include days the gate was confirmed on, and an approximate hourly path; they bound what the low volatility could be worth, they do not prove it. The two variants are tuned by nothing but are judged on the same four development years the gate was designed on, so a pass is weak evidence; only the forward test can add.
