# Pre-registration: swarm ideas not tried before (trials 83 to 85) and the complementarity agent

Written and committed **before** any of these results was computed. Date: 2026-10-20. Companion to `docs/research/preregistration-gate-next.md` (trials 81 and 82). The owner asked what has not been thought of and chose risk parity across threads, training for complementarity, convex consensus sizing, robustness bagging and idle-cash yield. Same limits as the gate follow-ups: the 2025+ data is spent for the pool, so everything here is judged on 2021-2024 and can only be confirmed forward.

## Trials

- **`thread-parity` (83).** The 16 price-trend agents are one bet counted many times, so weight the *threads*, not the agents. Every 60 days, cluster the agents as the gate does (4 clusters, average linkage on the correlation distance, data before the block only). A cluster's return is the equal mean of its agents; the weight of a cluster on a day is proportional to the inverse of its 60-day volatility known at the previous close; agents are equal-weighted inside their cluster. 5 bps per unit of weight change. No blend with equal weights and no look at performance: this is risk balancing, not return chasing.
- **`consensus-scaled` (84).** On the 22 agents with a position, let s be the share long on a day (known at the previous close, since positions are decided then). The scale is s divided by its mean over the previous 250 days (1 until 60 days exist), clipped to [0.25, 1.5] and capped so total exposure never exceeds 1.0. The return is the scale times the equal mix of the 22 agents' returns, less 5 bps per unit of exposure traded when the scale changes. The null is the same equal mix unscaled (`crypto-votes`).
- **`shadow-bagged` (85).** The shadow candidate's rule with the four SMA windows (50, 100, 150, 200) replaced by nine (40, 60, 80, 100, 120, 150, 180, 200, 250), same 40% volatility target, BTC and ETH half each, 10 bps per side, judged against the shadow candidate by the lab's replacement rule (probability its Sharpe is higher at least 0.8, drawdown no larger, Deflated Sharpe at least 0.75 at 85 trials). It tests whether removing parameter luck helps one agent before the idea is spread to the rest.

## Judgement

`thread-parity` and `consensus-scaled` are judged on 2021-01-01 to 2024-12-31 against `all-agents` (the equal mix of the 25-agent pool), `crypto-votes`, `swarm-4` and `gate-trailing`. Each qualifies **for forward testing only** if its Sharpe is at least `all-agents`' and its maximum drawdown no larger, or it is a risk reducer against `swarm-4` by the lab's rule (volatility ratio at most 0.9, drawdown no larger, probability at least 0.40). Deflated Sharpe at 85 trials is printed but cannot decide. Nothing is adopted on development evidence alone.

## Descriptive, no trial: idle-cash yield

The gate and the swarm are flat for much of the time. The report shows their return if the unused part of the capital (one minus the share of the book invested, for the agents with a position) earned the total return of the T-bill ETF the diversifier study uses as cash. It is a real-account effect only, since a prop firm's demo balance earns nothing, and it is shown for 2021-2024 and for the holdout days separately.

## The complementarity agent (a build, not a trial yet)

The lab's loop trains an agent against a locked suite. Here the suite's score would be the **marginal improvement to the swarm**, not the agent's own Sharpe: the change in the gate's Sharpe and drawdown on validation days when the new agent is added to the pool, with a penalty for correlation with existing threads, and with extra weight on "trend down, volatile" days, where most agents lose (`docs/research/results/swarm-threads.md`). The package, spec and locked suite are written by the main session (the guard blocks subagents from `evals/`), builders then work in their lanes on development data under the usual rounds, red-team and owner promotion. Every evaluation counts as a trial for the Deflated Sharpe, and a trained agent can be confirmed only forward. This is scaffolded after the three trials above report.

## What this cannot show

All three variants are evaluated on four development years that the gate itself was designed on, with 25 correlated agents and a handful of regimes. Passing is weak evidence; failing is informative. Cash yield and the prop-simulator figures are descriptive.
