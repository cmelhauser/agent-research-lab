# Pre-registration: a forward test of `four-coin` and `xrp-sol-trend` (trials 159 and 160)

Written and committed 2026-10-27, **before** any return after 2026-09-30 is read for these agents. The altcoin study (`preregistration-altcoins.md`) judged both on 2021-2024 data with the lab-wide trial count; the audit (`rejected-revisit.md`) found they failed the Deflated Sharpe bar only because of that count (`four-coin`: Sharpe 1.40 against the candidate's 1.13, P(better) 0.82). Their 2025+ holdout was spent by that study (`altcoins-holdout`, which confirmed only `sol-trend`), so there is no clean historical test left. The only honest test is forward in time.

## The agents (unchanged, no tuning)

`four-coin`: a quarter of the capital in each of BTC, ETH, XRP and SOL, each held by the shadow candidate's rule (average of the 50/100/150/200-day SMA indicators times the 40% volatility target, long or flat). `xrp-sol-trend`: half the capital on the XRP leg and half on the SOL leg. The comparison base is the candidate `btc+eth-ensemble`. 5 bps fee plus 5 bps slippage a side, free rebalancing, Binance spot daily bars for XRP and SOL and Coinbase for BTC and ETH, exactly as `lab/research/altcoins.py` builds them. Two trials, **159 (`four-coin`) and 160 (`xrp-sol-trend`)**.

## Window and decision (fixed now)

Forward days are the days from **2026-10-01** on that every leg has data for. `lab research altcoins-forward` reports them; it says "too few days" below 60 and the comparison below is **not decided before 120 forward days** (about February 2027, after Binance publishes the month's archive). At or after 120 days each agent is **supported** only if all hold over the forward days: its Sharpe is positive; its maximum drawdown is no larger than the candidate's; and its Sharpe is above the candidate's. Otherwise it is **not supported**. The window is not extended or shortened to improve a result, and a decision uses the first evaluation at or after 120 days.

## Descriptive context (no decision input)

The report also shows the development-period (2021-2024) Sharpe and Deflated Sharpe of both agents with the trial count of their own family (the four altcoin agents plus this study's), so the reader sees what the lab-wide count was hiding. This is arithmetic on numbers already seen and is never evidence for adoption.

## What a result can and cannot say

Four months of daily returns of two highly correlated coin baskets cannot separate an edge from luck unless the difference is large. "Supported" is a reason to keep a paper observation account going and to extend the window; it never changes an account or the swarm by itself, and the owner decides. "Not supported" is a reason to stop spending time on them.
