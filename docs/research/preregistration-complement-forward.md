# Pre-registration: the forward test of swarm-complement

Written and committed **before** any forward day exists for this agent. Date: 2026-10-20. The agent is the round-4 strategy, frozen at commit `af19dc9` (`agents/swarm-complement/tools/strategy.py`, byte-identical on the branch). The red-team review (`fail` for promotion, safe for forward observation) found that the acceptance bar was moved after the results were known and that the builder tuned to validation scorecards, so 2023-2024 is spent for this agent and only data after **2026-09-30** can add evidence.

## What is measured

`lab research complement-forward` runs the frozen strategy on the stored Binance 4-hour bars (hourly bars resampled), keeps the days from 2026-10-01, and uses the harness's own measurements (`lab/backtest/complement.py`) on those days only: the agent's returns scaled to the reference's volatility and mixed at 10% into (a) the walk-forward `gate-trailing` forward returns and (b) the equal mix of every pool agent, and the same mix for 20 zero-mean noise agents of equal volatility (the placebo floor).

## The criterion, fixed now

After **at least 120 forward days** and not before, the agent is confirmed as a complement only if all of these hold:

1. The mean change in Sharpe from the mix is at least the placebo floor (the 95th percentile of the 20 noise agents) on the same days.
2. Its own Sharpe over the forward days is at least 0.
3. The largest absolute correlation of its daily returns with any pool agent is at most 0.6.
4. On the forward days when the 60-day BTC trend (known at the previous close) is down, if there are at least 30 of them, its Sharpe is at least 0; if there are fewer, this condition is reported as untested, not passed.

Below 60 days the report only says that there are too few days; between 60 and 120 days it is a progress note. Nothing else is tuned, and the strategy is not changed. Confirmation is evidence for a decision by the owner on promotion; it does not promote the agent.

## Cadence

Rerun monthly with `lab research gate-forward`, after Binance publishes the month's archive (the 4-hour bars come from the Binance hourly archive).

## What this cannot show

A few months of one regime. A pass would show that the frozen agent behaved as a complement in that window, not that it will keep doing so.
