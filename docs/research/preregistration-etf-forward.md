# Pre-registration: a forward test of a spot-ETF activity agent

Written and committed on 2026-10-18, **before** any return from 2026-10-19 on exists. The owner asked for research on the Bitcoin and Ether ETFs. `IBIT` (from 2024-01-11) and `ETHA` (from 2024-07-23) have 11 and 5 months of history before the 2025 holdout, which is too little to develop a signal on without reading the holdout. So the only clean test is forward in time. The 2024-2026 history that exists today is **not** used to choose anything below; the rule is fixed here from the literature on fund flows and attention, and is evaluated only on data after the start date.

## The agent (one trial, not tuned)

`etf-activity`: combine the daily dollar volume (close times volume, Yahoo daily bars) of `IBIT` and `ETHA`. The flag is **on** while the 5-day average of that combined dollar volume is above its own 60-day average, **off** otherwise (rising fund activity read as rising demand). When on, it is long BTC and ETH with half the capital each, sized by the candidate's 40% volatility target; otherwise flat. The flag is known at the close of a trading day and applied to the next day's bar, the same lag as the other filters (`known_indicator`, availability one day after the date). Costs: 5 bps fee plus 5 bps slippage per side.

## Window

From **2026-10-19** (the first bar after this note) to **2027-04-18**, 181 days. The first evaluation is on or after 2027-04-19, using Coinbase BTC-USD and ETH-USD daily bars and the Yahoo bars as stored then. The window is not extended or shortened to improve the result. If data for the window are incomplete, the result says so and the test is not repeated.

## Decision (fixed now)

`etf-activity` is **supported** only if all three hold over the window: its Sharpe is positive; its maximum drawdown is no worse than the 50/50 BTC and ETH buy-and-hold's; and its Sharpe is above the candidate's (`btc+eth-ensemble`) Sharpe over the same days. Otherwise it is **not supported**. Neither outcome adds a paper account or changes the ensemble automatically; the owner decides. One trial is counted (total 52).

## What a result can and cannot say

Six months is far too short to show an edge: with daily noise this large a Sharpe difference of one is not distinguishable from luck. "Supported" is a reason to keep watching for another six months, not a reason to trade; "not supported" is a reason to stop spending time on it. The ETF flows themselves (creations and redemptions) are not free, so dollar volume is a rough proxy.
