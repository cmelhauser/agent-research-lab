
## Amendment 1 (2026-10-22, written before any number for this study was computed)

Data were fetched (SLV from 2006-04-28, USO from 2006-04-10, GLD from 2004-11, SPY from 2003) but no return, rule output or statistic was looked at. The amendment pins down details the text above left open:

1. **Standalone window.** The 200-day average and the volatility window need history, so the sleeve holds nothing for its first 200 bars. The standalone checks (condition 1 and the by-instrument table) run from the first day **all four instruments have a defined rule output** (about February 2007) to 2024-12-31, not from May 2006.
2. **Fill convention.** A rule output seen at a close is acted on at the **next** close and earned from there (position at day *t* = rule output at *t*-2), the convention of the ETF sleeves (`lab.research.diversifiers.asset_returns`). A cost of 5 bps is charged on each change of an instrument's position, times the sleeve weight.
3. **Rule parameters unchanged, including the annualisation.** `ensemble_rule` annualises realised volatility with 365 days (`PER_YEAR`), written for crypto; on 252-day data it overstates volatility by about 20% and so holds smaller positions. This is kept as is (no retuning), and stated as a limitation.
4. **Swaps.** The swap is charged on the notional held, per calendar night between two trading days (a Friday-to-Monday step is three nights), and enters the day's return. Weekends carry a zero return in the calendar paths.
5. **Calendar paths for the mix.** The sleeve's daily and worst-of-day returns (the day's low against the previous close, weighted by the held fraction, never better than the close return) are placed on the crypto swarm's calendar days from 2019-06-01 with zeros on non-trading days, and combined with the swarm's hourly paths as 75% swarm, 25% sleeve. The sleeve has no intraday detail beyond the day's low.
6. **Condition 4 sizes.** Both parts are scaled by the same size *s*; the condition must hold at **each** of s = 0.5, 0.75 and 1.0 (the sizes `swarm-long` reports): weak-quartile pass rate within a year no lower, stuck share (worse quartile) no higher, than the swarm alone at the same size.
7. **Bootstrap.** 20-day blocks, 2,000 resamples, seed 20261022. The correlation in condition 2 is on days when the sleeve's markets traded, 2019-06 to 2024-12, with the swarm's unsized daily returns.
8. **Firm subsets.** Breakout's list excludes gold: its subset is the S&P 500, silver and crude oil. HyroTrader lists none. The other surveyed firms list all four classes. Subsets are descriptive only.
