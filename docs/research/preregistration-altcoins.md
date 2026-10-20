# Pre-registration: XRP and SOL as additional coins

Written and committed **before** any SOL result was computed. Date: 2026-10-19. The owner asked for XRP and SOL as additional tokens to trade and to use in analysis, with agents for them. Only data was fetched before this was written (Binance spot daily and hourly bars for `XRPUSDT` and `SOLUSDT`, Binance USD-M hourly bars and funding for both, Coinbase `SOL-USD` daily bars); no return was computed.

## Why these two, and how the universe is fixed

Both are on Coinbase (spot, so tradable by US users) and are among the largest coins by volume. The choice was made by the owner, not by returns, which keeps the survivorship problem of `docs/research/preregistration-basket.md` out of it: the universe is exactly **BTC, ETH, XRP and SOL**, and nothing else is added or dropped after seeing results. Binance spot is the price source for XRP and SOL, as for XRP in the third batch (Coinbase's XRP history has a gap from the 2021-2023 listing suspension and its SOL history starts in mid-2021). Binance daily bars are the lab's standard second source.

## Data limit

SOL's Binance history starts in August 2020, and the breadth filter needs 100 days of history, so every row of this study starts on **2021-01-01** and ends 2024-12-31 (`split.training`, cut on `available_at`). That is four years. The Deflated Sharpe and the acceptance-bar simulations both say four years is thin: a positive result is weak evidence, a failure is not strong evidence of absence. **The 2025+ data is not read.**

## Agents (four new trials, numbers 65 to 68)

Every agent uses the shadow candidate's rule on each coin it holds (mean of the 50/100/150/200-day SMA indicators times the 40% volatility target, long or flat), decisions at the close, fills at the next open, 5 bps fee plus 5 bps slippage per side, legs averaged with free rebalancing. The comparison base is `btc+eth-ensemble` (the shadow candidate) on exactly the same dates.

1. `sol-trend` (trial 65): the rule on SOL alone.
2. `xrp-sol-trend` (66): half the capital on the XRP leg and half on the SOL leg. (`xrp-trend`, the rule on XRP alone, was trial-counted in the third batch; it is run again here on this window as a leg and a context row, not as a new trial.)
3. `four-coin` (67): a quarter of the capital in each of BTC, ETH, XRP and SOL.
4. `breadth` (68): the candidate (BTC and ETH, half each) held only while **at least two of the four coins closed above their own 100-day average** on the last closed bar (daily availability: a bar's close is known one day later, as everywhere in the lab). This is the "use the coins as information" agent: XRP and SOL are inputs to a decision about BTC and ETH.

A fifth possibility, an ensemble of the entry-rule winners among agents 1 and 2 with the candidate, is built only if one of them qualifies and is trial 69. The Deflated Sharpe counts **69 trials**: the 57 used through the band study, the 3 reserved for P7 (62-64), the 4 agents and the possible ensemble.

## Decision rules (fixed before the run)

- **Additive agents** (`sol-trend`, `xrp-sol-trend`) must diversify the candidate: Deflated Sharpe at 69 trials at least 0.75 and correlation of daily returns with the candidate at most 0.85 (the entry rule of the earlier ensemble studies). Joiners are mixed with the candidate in equal shares and the mix is judged by the existing replacement rule (probability its Sharpe beats the candidate's at least 0.80, drawdown no larger, Deflated Sharpe at least 0.75) or the risk-reducer rule, exactly as in `ensemble-three`.
- **Replacement agents** (`four-coin`, `breadth`) are judged directly against the candidate by the replacement rule and the risk-reducer rule (volatility ratio and the other conditions as in `lab/research/moments.py`), as the basket was. The scaled-exposure diagnostic is printed for any risk reducer.
- Costs: the study runs at 10 bps per side so it is comparable with every earlier batch. XRP and SOL spreads are wider than BTC's, so the report also prints the three coin-holding agents at **30 bps per side** as a descriptive table (not a decision input). A qualifier whose edge disappears at 30 bps is not carried forward.
- A qualifier gets a one-shot 2025+ holdout in a separate pre-registration (its command is written only then), and only after that may it become a paper account (the owner's decision). Prop-firm use needs hourly paths and funding for XRP and SOL in the challenge simulator (`prop.COINS`, `HOURLY_BARS`, `FUNDING`); that extension is only built for a holdout-confirmed qualifier and adds no trials.
- If an agent qualifies, it becomes an `agents/<name>` package by `lab clone` from the closest existing trading agent and is trained, red-teamed and promoted through the lab's normal loop (`docs/PLAN-research.md`, section 4). The research rule here is the specification the evaluator turns into a locked suite; builders never see the suite.

## Descriptive analytics (no decision, no trials)

The report adds, for the four coins on the same dates: the correlation matrix of daily returns; each coin's beta to BTC; annualised volatility; buy-and-hold maximum drawdown; the worst one-day return (the number that matters for a daily-loss cap); the mean annual funding rate on the Binance perpetual (what a long position pays, relevant to the prop track); and the average pairwise correlation by calendar year. These are context and are never used to choose a rule.

## What this cannot show

Four years of data for SOL, one that includes its 2022 collapse and 2023-24 recovery; XRP's history is dominated by a few legal-news jumps; both coins are highly correlated with BTC in stress, so diversification gains are likely to be smaller than the average correlation suggests; and Binance spot prices are not the prices a US user would trade on Coinbase.
