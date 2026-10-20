# One-shot holdout: gate-trailing as a risk reducer

Run once on 638 days from 2025-01-01 to 2026-09-30. Fixed before the holdout was read (`docs/research/preregistration-gate-holdout.md`). The pool agents' own 2025+ results were already known; the gate's combination of them was not.

**`gate-trailing` is confirmed as a risk reducer.** Replacing the swarm's equal votes with it is recommended to the owner (nothing is changed automatically).

| condition | value | holds |
|---|---|---|
| volatility at most 0.9 times the swarm's | 0.5669 | True |
| maximum drawdown no larger than the swarm's | - | True |
| Sharpe at least the swarm's (difference shown) | 0.3663 | True |
| P(Sharpe beats the swarm's) at least 0.4 | 0.759 | True |

## The same days (context, not part of the decision)

| strategy | Sharpe | annual vol | max DD | CAGR |
|---|---|---|---|---|
| swarm-4 | 0.8754 | 0.1736 | 0.1864 | 0.1468 |
| all-agents | 0.3338 | 0.1809 | 0.2394 | 0.04506 |
| btc+eth-ensemble | 0.7288 | 0.2102 | 0.2071 | 0.1402 |
| gate-trailing | 1.242 | 0.0984 | 0.05641 | 0.1245 |
| gate-ridge | 0.707 | 0.119 | 0.0984 | 0.08014 |
| gate-boost | 0.551 | 0.1191 | 0.1108 | 0.0603 |

## Sharpe by calendar year

| year | swarm-4 | all-agents | btc+eth-ensemble | gate-trailing | gate-ridge | gate-boost |
|---|---|---|---|---|---|---|
| 2025 | 1.005 | 0.216 | 0.4443 | 1.191 | 0.5166 | 0.6273 |
| 2026 | 0.6873 | 0.5233 | 1.276 | 1.305 | 1.073 | 0.4291 |

About 21 months of one regime; a pass would show the gate reduced risk without costing Sharpe in this window, not that it will keep doing so.
