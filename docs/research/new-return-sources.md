# New return sources that are not more correlated crypto trend

Designed 2026-10-23 (lane C, step C6 of `docs/PLAN-swarm-profit.md`). Nothing here has been run. The aim is a source whose returns do not move with the crypto trend agents (their pairwise correlation is 0.5 to 0.9 and rises in crashes), that a prop account can also trade (USDT perpetuals or crypto CFDs, no shorting of spot, no second venue), and that costs few trials.

## What has already been closed

| idea | verdict | evidence |
|---|---|---|
| Index and commodity CFD trend sleeve | failed: the overnight swap removes the edge | `results/cfd-sleeve.md` |
| More coins (ETH, SOL, XRP, LTC, BCH) | beta, not diversification | `results/altcoins-study.md`, `basket-study.md` |
| Derivatives signals (funding, open interest, positioning, taker flow, basis) | no confirmed signal | `results/derivs-confirmation.md` |
| On-chain signals | no confirmed signal | `results/onchain-confirmation.md` |
| Short trend on perpetuals | failed all four conditions | `results/short-trend-study.md` |
| ICT price-pattern bots | never passed their bars | `results/swarm-findings.md` |
| Volatility-forecast overlays (EWMA, HAR, GARCH, Kalman, Markov) | none replaced the candidate | `results/moments-study.md`, `timeseries-study.md` |

## Candidates, ranked

| # | source | why it could be independent | prop-compatible | data | cost | main risk |
|---|---|---|---|---|---|---|
| 1 | **Calendar and flow regularities** (day of week, month end, funding-time and US-session effects) on BTC and ETH hourly bars | driven by who trades when, not by trend | yes (perps) | have 2017+ hourly bars | a small, fixed family of rules, pre-registered | usually small and unstable; the Deflated Sharpe will punish the family size |
| 2 | **Short-horizon mean reversion or breakout with the floor-aware sizer** on 15m to 1h bars | a different horizon from the daily trend rules | yes | have 5m, 15m, 1h | one rule per horizon | costs: the timeframe scan found edges of tens of bps against about 20 bps round trip |
| 3 | **Funding-rate regime as a timing filter for the existing book** (not a standalone source) | funding extremes mark crowded positioning | yes | Binance funding from 2020 (about 1.7 years in the earlier study) | one filter, one trial | the derivatives study already found nothing confirmed; only worth re-testing with the longer history |
| 4 | **Spot-perp basis or funding carry** | market neutral by construction | **no**: needs two venues and a short; the prop firms offer one account | Coinbase INTX funding recorded since 2026 | n/a | not available to a US spot account or a single prop account |
| 5 | **ETF flow activity** (IBIT, ETHA dollar volume) | flows rather than prices | yes (as a filter) | being recorded; evaluated once on 2026-10-19 to 2027-04-18 (`preregistration-etf-forward.md`) | already one trial | needs the forward window to finish |
| 6 | **Cross-sectional rotation within the prop-listed majors** | relative, not absolute | yes | have it | the `rotation` agent exists and survives the zero test; it did not beat the equal mix | no edge over the pool |

## Status, 2026-10-31

Candidates 1 and 3 are closed: none of 12 and none of 8 joined (`results/calendar-flow.md`, `results/funding-regime.md`). Candidate 2 waits for real fills. Candidate 5 waits for its window to end. The order below is the original one. Coinbase INTX funding history actually reaches back to 2023-03.

## Recommended order

1. **Do nothing new until the forward windows speak** (5 and the monthly `gate-forward` and `complement-forward` runs): they are the only fair tests and cost no trials.
2. **Candidate 1 first**, as one pre-registration: at most 12 rules fixed in advance (4 day-of-week and month-end rules on BTC and ETH, 4 session rules), trial count stated, 2025+ unread, the entry bar the same as every other agent (Deflated Sharpe at least 0.75 over all trials counted so far, correlation with the candidate at most 0.85, and a Romano-Wolf p below 0.05 within its own family).
3. **Candidate 2 second**, only if candidate 1's costs are understood: it needs the execution-shortfall report on real fills before a 20 bps cost assumption can be trusted.
4. **Candidate 3** only with the longer funding history and as a filter on the existing book.

## What a pass would mean

A passing candidate becomes one more equal vote in the swarm paper account and is watched forward; it is not traded before it has 120 forward days. Most of these will fail, and a failure is information: it is the lab working as designed.
