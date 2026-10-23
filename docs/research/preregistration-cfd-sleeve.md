# Pre-registration: a trend sleeve on index and commodity CFD proxies for the prop lane

Written and committed **before** any number for this study was computed. Date: 2026-10-22. The owner approved it the same day (plan section 12 of `docs/PLAN-pilot-own-capital.md`). Nothing in `lab/` implements it yet; the code follows this file, and any change to this file after a result is seen must be recorded as a dated amendment, not an edit.

## The question

The owner wants the strategy to use only assets a prop account can trade. Five of the seven surveyed firms list index and commodity CFDs (`docs/research/prop-firms.md`; HyroTrader lists none, Breakout lists the S&P 500, crude oil and silver but no gold). The ETF sleeves the lab tracks (BIL, DBMF, PDBC, SPY) are not prop instruments. **Does one trend sleeve on index and commodity CFD proxies diversify the crypto swarm well enough, after a prop firm's overnight swaps, to be worth adding in the prop lane?**

## The sleeve (one rule, fixed, not tuned: trial 95)

* **Instruments (fixed now):** S&P 500, gold, silver and crude oil, equal weight (25% of the sleeve each).
* **Proxy data:** Yahoo daily bars (`lab data yahoo-daily`), **unadjusted split-adjusted closes, no dividends** (a CFD pays no dividend): SPY for the S&P 500, GLD for gold, SLV for silver, USO for crude oil. The sleeve starts on the first date all four exist (about May 2006) and ends 2024-12-31. Futures series were rejected as proxies because of roll gaps and the negative crude print of April 2020; the ETFs have their own tracking error (USO especially), which is a stated limitation.
* **Rule per instrument:** the lab's existing averaged-trend rule, unchanged: the mean of the indicators "close above its 50, 100, 150 and 200-day average" times a 40% volatility target (`lab.research.portfolio.ensemble_rule`), long or flat, decided at a close and filled at the next close, capped at 1.0 times capital per instrument (CFD leverage is allowed but unused). No parameter is fitted.
* **Costs (a grid, all reported):** commission plus spread of **5 bps per side** on each change in position; an overnight **swap** charged on the notional held, in three settings: **0 bps/night**, **1.4 bps/night** (about 5% a year, the base case) and **5 bps/night** (Velotrade's stated 0.05%, about 18% a year). Weekends and holidays: the swap is charged per calendar night.

## Windows and what is not read

* Development and decision window: **2006-05 to 2024-12-31** for the standalone checks; **2019-06-01 to 2024-12-31** for everything involving the crypto swarm (its history starts there).
* The **2025+ data is not read** for any of these instruments. If the sleeve passes, a single one-shot holdout command (`lab research cfd-sleeve-holdout --confirm-one-shot`, pre-registered separately before it is written) reads 2025-01-01 onward once.

## The decision (all four conditions, at the base-case swap of 1.4 bps/night)

The sleeve **joins the prop lane's candidates** only if all of these hold:

1. **Standalone:** the Sharpe after costs over 2006-05 to 2024 is positive, and the 5th percentile of a 20-day block bootstrap (2,000 resamples) of the Sharpe is above 0.
2. **Diversification:** the correlation of its daily returns with the crypto swarm's (`swarm-long`'s three-member crypto swarm, unsized, 2019-06 to 2024-12) lies between -0.30 and +0.30.
3. **Marginal value in returns:** a mix of **75% crypto swarm and 25% sleeve** (daily rebalance, returns unsized) over 2019-06 to 2024-12 has a Sharpe no lower than the swarm's alone and a maximum drawdown no larger.
4. **Marginal value in the prop simulator:** the same 75/25 mix, run through the 32-cell no-clock static-floor family with both P2 layers at 30 bps per side (`lab.research.prop`), has a weak-quartile pass rate within a year no lower than the swarm's alone, and a stuck share no higher. The sleeve's intraday lows are taken as its daily lows, and its swap and costs are charged inside the paths.

Also reported, not decisions: the same table at swaps of 0 and 5 bps/night (if the sleeve passes at 1.4 but fails at 5, it is **firm-specific**, usable only where the swap is low); each instrument alone; the sleeve restricted to each firm's instrument list (Breakout: S&P 500, silver, crude; the others as in `prop-firms.md`; HyroTrader: none); the correlation by calendar year including 2022; the worst 20-day return of the sleeve and of the mix.

## Why one trial and no tuning

The instruments and the rule are fixed here, the rule is the one already used for the crypto accounts, and the cost grid is a sensitivity, not a search. The count is one trial (95), reported in the study. A pass on this sample is weak evidence: an equity-bond-commodity trend rule has a long literature, but the ETF proxies, the 2006-2024 sample (one long bull market in equities) and a correlation near zero measured on 5.5 years of crypto history can all mislead. A 2022-style regime, where trend sleeves and crypto both fell, is the case to look at first in the by-year table.

## What it cannot show

That the CFD at a given firm tracks its ETF proxy (spreads, funding and slippage differ; the firms' CFD prices were not read), that the firm will allow a bot to trade it (`docs/research/firm-questions.md` lists the questions), or that the prop pass rate rises: the simulator's pass rate depends on absolute return, and a low-volatility sleeve can only help by reducing drawdown inside the floors. A pass would justify a paper account on the sleeve, not an order.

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
