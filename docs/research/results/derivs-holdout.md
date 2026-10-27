# One-shot holdout: the BTC longs-crowded filter

Run once on 638 days from 2025-01-01 to 2026-09-30. Fixed before the code existed (`docs/research/preregistration-derivs-holdout.md`), holdout rule v2: every condition on the holdout days alone.

**Label: rejected.**

| condition | holds |
|---|---|
| filtered Sharpe and CAGR above zero | yes |
| Sharpe at least the base rule's | no |
| drawdown no larger than the base rule's | yes |
| at least 80% of bootstrap resamples with Sharpe above zero | no |
| P(Sharpe higher than the base's) at least 0.5 | no |
| flagged on at most 40% of days | yes |

| figure | value |
|---|---|
| days | 638 |
| filtered Sharpe / base Sharpe | 0.355 / 0.397 |
| CAGR (filtered) | 0.0548 |
| max drawdown, filtered / base | 0.219 / 0.220 |
| bootstrap share with Sharpe above zero | 0.6275 |
| P(filtered Sharpe higher than base) | 0.4285 |
| share of days flagged | 0.0721 |

About 21 months of one regime: a pass would show the filter did not hurt and probably helped in this window, not that it will keep doing so.
