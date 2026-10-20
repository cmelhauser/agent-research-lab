# Pre-registration: one-shot holdout of the trailing-performance gate as a risk reducer

Written and committed before any code that reads the 2025+ data for the gate was written. Date: 2026-10-20. Follows `docs/research/results/gate-study.md` (pre-2025, `docs/research/preregistration-gate.md`, trials 75 to 77). **The owner asked for this follow-up; running it needs the owner's separate go-ahead.**

## Why, given the development result

On 2021-2024 `gate-trailing` (clusters of all 25 agents; each cluster's weight half equal and half its trailing 60-day Sharpe) had 69% of the current swarm's volatility, a lower maximum drawdown (0.117 against 0.220), a probability of 0.54 that its Sharpe beats the swarm's, and a Sharpe of 1.207 against 1.154. It meets every part of the lab's risk-reducer rule **except** the Deflated Sharpe (0.49 at 77 trials, bar 0.75), so by the pre-registered gate rule it did not earn trust. It also did not beat the equal mix of every agent on Sharpe (1.236). This follow-up therefore asks a narrower question that the 2021-2024 data cannot answer: does the volatility reduction survive out of sample **without** a lower Sharpe than the swarm? It is one more trial (78).

## What is tested

`gate-trailing`, unchanged (same 25-agent pool, 4 clusters, refit every 60 days on all earlier data, 60-day trailing Sharpe, 0.5 blend, 5 bps per unit of weight change), run walk-forward from **2025-01-01 to the latest day on which every pool agent has data**. The refits use everything before each block, including 2025 blocks already passed. The comparison base is `swarm-4` (incumbent, shadow, `dollar-weak` and the mean of the three ETF sleeves, equal votes). The pool agents' own 2025+ results are spent and known; the gate's combination of them is not.

## Confirmed as a risk reducer only if all four hold on the holdout days

1. Its annual volatility is at most 0.90 times `swarm-4`'s (the lab's risk-reducer limit).
2. Its maximum drawdown is no larger than `swarm-4`'s.
3. Its Sharpe is **at least `swarm-4`'s**. Scaling the swarm down to the same volatility leaves its Sharpe unchanged, so a gate that only holds less cannot meet this.
4. The block-bootstrap probability that its Sharpe beats `swarm-4`'s is at least 0.40 (the lab's "not worse" limit).

The Deflated Sharpe is not a condition here: on about 21 months at 78 trials it cannot reach 0.75 for any strategy, and the development result already failed it. Reported but not part of the decision: the Sharpe and drawdown of `all-agents`, `gate-ridge` and `gate-boost` over the same days (not re-tuned), the 2025 and 2026 figures separately, and how the weights moved between clusters.

If all four hold, replacing the equal-vote rule of the swarm paper account with this gate is *recommended to the owner*, who decides; nothing changes automatically. If not, the swarm keeps equal votes and the gate is closed.

## One shot

`lab research gate-holdout --confirm-one-shot` (written only after this document is committed) runs once, refuses a second run and records itself in `docs/research/holdout-records.jsonl`. Nothing is changed afterwards to improve the result.

## What a result can and cannot say

About 21 months of one regime, in which the individual agents were weak or mixed. A pass would show that the gate reduced risk without costing Sharpe in that window, not that it will keep doing so, and the development evidence for it is below the lab's bar. A fail is informative; a pass is not proof.
