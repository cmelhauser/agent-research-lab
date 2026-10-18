# Pre-registration: a third batch of signal agents

Written and committed **before** any of these agents was run. Date: 2026-10-17. Follows `docs/research/preregistration-ensemble-two.md`. The owner asked for more macro filters, USDC and stablecoin liquidity, the Bitcoin and Ether ETFs, and XRP. Only the data was fetched before this was written (FRED `DFII10` and `WALCL`, DefiLlama USDC supply, Yahoo `GBTC`, `IBIT`, `ETHA`, Binance `XRPUSDT` daily bars); no agent was run and no return was computed.

## Window and costs

Same as the second batch: **2019-06-01 to 2024-12-31** (`split.training`), the same dates for the candidate (`btc+eth-ensemble`) and every agent, 5 bps fee plus 5 bps slippage per side, decisions at the close, fills at the next open, positions capped at 1 and sized with the candidate's 40% volatility target. **The 2025+ data is not read.** FRED values are first releases and usable only from their `available_at`; daily Yahoo and DefiLlama values are usable one day after their date.

## Agents (ten trials, none tuned, directions fixed now and never flipped)

Each filter agent trades BTC and ETH with half the capital each, long (volatility targeted) while its condition holds, flat otherwise.

1. `real-yield-falling`: the 10-year real yield (FRED `DFII10`) is below its own 100-observation average.
2. `fed-liquidity`: Federal Reserve total assets (FRED `WALCL`, weekly) are above their own 26-observation average.
3. `m2-accelerating`: the 12-observation growth rate of M2 (FRED `M2SL`, monthly) is above its own 12-observation average.
4. `curve-steepening`: the 10-year minus 2-year Treasury yield (FRED `DGS10` minus `DGS2`) is above its own 100-observation average.
5. `nasdaq-trend`: the Nasdaq Composite (FRED `NASDAQCOM`) is above its own 100-observation average. (A stock-market risk-on filter; the first batch's `macro-risk-on` used the same idea on 2018 data and failed, this one is on the window from 2019-06 and counts as its own trial.)
6. `usdc-growing`: USDC supply (DefiLlama) is higher than it was 30 observations earlier.
7. `usdc-share`: USDC's share of total stablecoin supply is above its own 100-observation average (a rising share read as demand for the regulated, exchange-linked dollar token).
8. `gbtc-premium`: the ratio of the GBTC price to the Coinbase BTC-USD close is above its own 100-observation average (a rising premium or narrowing discount read as institutional demand). The ratio drifts down with the trust's fee and the discount closed when GBTC became an ETF in January 2024, so the signal is expected to carry information only before then; the test runs through 2024 anyway, because the window is fixed.
9. `xrp-trend`: the candidate's own rule (averaged 50/100/150/200-day SMA trend, 40% volatility target) on XRP alone, using Binance `XRPUSDT` daily bars (Coinbase's XRP history has a gap from the 2021-2023 listing suspension).
10. `three-coin`: the candidate's rule on BTC, ETH and XRP with a third of the capital each.

Not tested, stated now so it is not mistaken for an omission: the spot Bitcoin and Ether ETFs (`IBIT`, from January 2024; `ETHA`, from July 2024). They have under a year of pre-2025 history, so any signal built on them (flows, volume, premium) cannot be developed without reading the holdout. Their prices are stored for later; they enter research only once there is history enough, or as a pre-registered forward test on recorded data.

Trials counted for the Deflated Sharpe: **51** (the 40 already counted, these 10, and the ensemble).

## Entry rule, ensemble and decision (unchanged)

An agent joins only if its Deflated Sharpe at 51 trials is at least **0.75** and the correlation of its daily returns with the candidate's is at most **0.85**. The ensemble is the equal-weight average of the candidate and every agent that joined and is compared with the candidate exactly as before: it **replaces** it only if the 20-day block-bootstrap probability that its Sharpe beats the candidate's is at least **0.80**, its maximum drawdown is no larger and its Deflated Sharpe at 51 trials is at least **0.75**; it is a **risk reducer** if its volatility is at most 0.90 of the candidate's, its maximum drawdown is no larger, the probability is at least 0.40 and the Deflated Sharpe is at least 0.75, with the scaled-down-candidate diagnostic. An agent that joins is then tested once on the 2025+ holdout under a rule written down before that run, and nothing becomes a paper account without the owner's go-ahead. STRC stays a separate safe sleeve outside the ensemble. If no agent joins, no ensemble is built, and a descriptive all-agents mix is reported but is not a decision input.

## What this cannot show

Five and a half years of daily data. Macro series change slowly, so they give few independent observations, and ten more trials lower the Deflated Sharpe of everything counted so far. GBTC's premium has no meaning after the conversion. XRP's history is dominated by a few legal-news jumps.
