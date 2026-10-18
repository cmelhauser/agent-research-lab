# Pre-registration: the challenge simulator and its rule family

Written and committed on 2026-10-18, **before** the simulator was run on any strategy. Milestone P1 of `docs/PLAN-prop.md`. The simulator is a harness, not a strategy, so it adds no trials; what is fixed here is *how strategies are scored*, so that no result can be chosen after the fact from the best cell of the family.

## The rule family (ranges drawn from the seven firms surveyed, not any one firm)

Every combination of: phases **one** (target 10%) or **two** (10% then 5%, the floor and qualifying count reset for phase two); daily loss cap **3%** or **5%** of the phase's starting balance, tested against the day's close and, where hourly data exist, the worst intraday point; floor **6%** or **10%** below the phase's start, **static** or **trailing** (the floor follows the running peak of end-of-day equity, with no cap at breakeven, the stricter reading); qualifying days **none** or **5 days at +0.8%** of the starting balance; time limit **none, 30 or 60 days** per phase; consistency cap **none** or **the best day at most 40% of the profit** at the moment the target is reached. That is 192 rule sets. A funded account is simulated under the same cap and floor for one year from the day it is funded.

## Strategies, sizes and costs (all fixed)

Strategies: the incumbent (`sma100+voltarget`), the shadow candidate (`btc+eth-ensemble`), `dollar-weak`, the equal-weight crypto trio, the four-account ensemble with the ETF sleeves, and BTC buy and hold. Sizes: **0.25, 0.5, 0.75 and 1.0** times the strategy's own position (no leverage above 1). Costs: **10, 30 and 60 bps per side**. Start dates every 14 days over the full stored history from 2019-06-01 (the 2025+ data is already spent for these strategies; the simulator reads it because it is descriptive, and the report says so). A start is "decided" when its outcome is known within 400 days; rule sets with fewer than 20 decided starts are skipped.

## Intraday data

Daily-cap breaches use the worst intraday equity point from hourly bars (Coinbase BTC-USD hourly; Binance ETHUSDT hourly for ETH), with each day's position fixed at the strategy's held weight; days or strategies without hourly data (the ETF sleeves, and the days after the hourly archive ends) use the daily close only, and the report flags this. Tick-level breaches are still understated.

## Scoring (fixed)

* **Primary score:** the **25th percentile across the 192 rule sets** of the probability of passing (decided starts only). A strategy is judged by its weak quartile, never its best cell.
* **Secondary:** across the family, the median of the median days to pass; the 25th percentile of the probability that a funded account survives one year; and a rough expected value per attempt using a generic **$800 fee, $100,000 account and 80% split**, with the funded months capped at twelve.
* **Reported size:** for each strategy, the one of the four sizes with the highest primary score. The grid is four fixed values and is not refined afterwards.
* **Costs:** the primary score is reported at each cost level; the decision level for later milestones is **30 bps**, between the lab's assumption and a retail taker fee.

## What a result can and cannot say

Pass rates come from the history the strategies were selected on and are optimistic; the family is a set of plausible rule shapes, not any firm's current terms; firm execution (spreads, funding, slippage, platform outages) is not modelled; and no simulation removes firm risk (payout denial, shutdown). The simulator's job is to rank designs and sizes under the general shape of an evaluation, which is what later milestones are scored by.
