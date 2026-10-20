# Pre-registration: the memory swarm (trials 79 and 80)

Written and committed **before** any memory-swarm result was computed. Date: 2026-10-20. The owner proposed a swarm in which agents vote and communicate, with a memory of what happened as it works through the data, so that the swarm learns from that memory and the common threads and differences between agents show. This document turns that into two testable variants and says how they are judged.

## What the descriptive tables showed (`docs/research/results/swarm-threads.md`, 2019-06 to 2024-12, exploration on development data)

- **Threads.** Sixteen of the 22 agents with a position vote alike (price trend and most macro filters); `dollar-weak` stands alone; `squeeze-breakout`, `dip-buy` and `gbtc-premium` form a contrarian thread; `fed-liquidity` and `usdc-share` form a liquidity thread. `macro-riskon` and `nasdaq-trend` are the same rule under two names, so the pool counts it twice (an existing quirk, left as is so the confirmed gate is not changed after its holdout).
- **Consensus.** The share of agents long carries information: on days when at least 80% were long the market's mean daily return was 0.50% and 56% of days were up; at 20-60% long it was 0.02-0.13%.
- **Dissent.** Most agents lost money on the days they voted against the majority; `macro-riskon`, `nasdaq-trend`, `curve-steepening`, `usdc-share`, `analog-daily`, `m2-accelerating` and `liquidity` gained.
- **Regimes.** Almost every agent earns its Sharpe when the 60-day trend is up (3 or more when volatile). The agents that still earn when the trend is down are the macro and liquidity ones (`usdc-share`, `curve-steepening`, `macro-riskon`, `nasdaq-trend`, `vix-calm`, `m2-accelerating`); price-trend agents lose there.
- **Lead and lag.** The lag estimate hit the edge of its range for slow filters, so it says only that macro filters turn earlier than price rules; it is not used.

## The memory

Walk-forward and **single pass**: the swarm only ever learns from days that have already happened. Running repeatedly over the same history would fit it to that history, so the "learning on each pass" is the online update as time moves forward, and a second pass over the development data would be a new trial.

- **Context** of a day, known at the previous close: whether the 60-day BTC return is positive, and whether 20-day volatility is above its expanding median (four contexts).
- **Gain** of an agent on a day: its return minus the mean return of all agents (what it added over the swarm).
- **Memory** of an agent: the exponentially decayed sum of its gains (half-life 90 observations of that memory), kept globally and separately for each context.
- **Vote weights.** The agents' memories are standardised across agents (z-score), weights are proportional to exp(0.5 x z), and the final weight is 0.5 x equal + 0.5 x that, as in the gate. 5 bps per unit of weight change. No decision until 365 days of memory exist (equal weights until then).

## Variants

1. `memory-global` (trial 79): all days update, and are read from, one memory.
2. `memory-context` (trial 80): the memory of the day's own context is used once that context has at least 30 observations; otherwise the global memory.

Communication between agents is represented by the shared quantity each agent is scored against, the swarm's mean return (an agent's gain is its difference from the others), which is what lets the memory separate agents that add something from agents that echo the majority. An explicit dissent memory was considered and left out to keep the number of trials at two.

## How they are judged

Evaluation window 2021-01-01 to 2024-12-31, the pool and costs of the gate study. The base is now `gate-trailing` (confirmed as a risk reducer on the 2025+ holdout); `swarm-4` and `all-agents` are shown. A variant **replaces `gate-trailing`** only if it meets the replacement rule against it (probability its Sharpe is higher at least 0.8, drawdown no larger, Deflated Sharpe at least 0.75 at **80 trials**), or the risk-reducer rule against it. Whatever the answer, the 2025+ data is spent for this pool (the gate holdout used it), so no variant gets a holdout; a variant that passes goes to **forward testing only**, recomputed on the data that arrives after 2026-09-30 and compared with `gate-trailing` and the equal-vote swarm.

## What this cannot show

Four years of evaluation and a handful of regimes; gains from remembering which agent was recently good are what the trailing gate already captured crudely, so the room for improvement is small and the risk of fitting noise is large. A negative result means these fixed choices did not beat the gate, not that no memory design can.
