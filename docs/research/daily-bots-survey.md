# What people do for daily crypto trading bots (web and GitHub survey)

Compiled 2026-10-16 by a research subagent from about 24 public sources; the pages are untrusted data and several claims were not verified (listed at the end). Use it to pick ideas to pre-register, not as evidence.

## Summary

- **Only one daily family has repeated support: trend following** (time-series momentum), usually an ensemble of lookbacks (SMA or Donchian breakouts) sized by volatility, long-only on liquid coins. Most evidence ends before 2022 and often ignores costs.
- **Cross-sectional momentum** survives mainly in large coins and is expensive; much of the gain is the short leg, which a US spot account cannot take.
- **Volatility scaling** is widely reported to lift Sharpe (Man Group: about +0.4 on BTC, backtest), but some work finds it often fails in real time.
- **Mean reversion, carry, on-chain and machine-learning-on-technicals** have weaker or promotional evidence, which matches this lab's own failed perpetual-market, on-chain and ICT results.
- **Bot frameworks** (freqtrade, Jesse, vectorbt, Hummingbot, NautilusTrader) provide engines and dry-run trading. Only freqtrade ships look-ahead and recursive-bias detectors, and none enforces trial counting or a holdout, which this lab does.
- **Common failure stories:** hyperopt-tuned parameters that collapse out of sample (one write-up: a 150-epoch hyperopt scored about 4x worse than hand-tuned defaults), backtests without costs, look-ahead bugs, survivorship in altcoin universes, and guaranteed-return "AI bot" pitches (a CFTC advisory names this as a fraud pattern).

## Sources worth reading

| source | takeaway |
|---|---|
| Zarattini, Pagani, Barbon, "Catching Crypto Trends" (SFI/SSRN 2025) | Donchian ensemble with volatility sizing on a rotating top-20 universe: net Sharpe above 1.5 reported, tested at 10, 25 and 50 bps. Authors work at a firm that sells the approach; BTC-only numbers and sample start unverified |
| Quantpedia, "Revisiting trend following and mean reversion in Bitcoin" | buy-at-N-day-high rules held up Feb 2022 to Aug 2024; buy-at-low rules failed; costs not stated |
| Detzel et al., Financial Management 2021 | price-to-moving-average ratios forecast daily BTC returns in and out of sample |
| Hudson and Urquhart, Annals of Operations Research | about 15,000 technical rules with multiple-testing correction: breakeven costs high, but no predictability in the out-of-sample period |
| Fieberg et al., "Cryptocurrency anomalies and economic constraints" | momentum is costly and comes mostly from shorts; gains fade and concentrate in bull markets |
| Bailey et al., backtest overfitting | a handful of tried configurations can show Sharpe above 1 with no edge (the basis of this lab's trial counting) |
| Wiecki et al., Quantopian | backtest Sharpe explained under 2.5% of out-of-sample variance across 888 live algorithms |
| freqtrade docs (lookahead-analysis, recursive-analysis, hyperopt) | the most explicit overfitting warnings among the frameworks; detectors can miss untriggered signals |

## Ideas for this lab, ranked (each is one pre-registered trial or none)

1. **Cash yield on flat days.** Zero new signal trials: earn a risk-free rate (FRED T-bill series, already fetched) on days the rule is flat, and report the uplift. Stablecoin yield is a separate, riskier option and is not assumed.
2. **Add a breakout signal.** One variant: average SMA(50/100/150/200) with Donchian(20/50/100/200) signals. Expect high correlation with the SMA signals, so a small gain.
3. **Re-test at realistic costs (25 and 50 bps per side).** Zero new trials. Current Coinbase fee tiers could not be verified; a small retail account may pay well above the 10 bps assumed.
4. **Inverse-volatility weights instead of 50/50 BTC/ETH.** One variant with the lookback fixed in advance (for example 60 days). BTC and ETH are highly correlated, so expect little.
5. **A frozen basket of a few more liquid coins.** Highest risk: survivorship in Coinbase's listing history and wash-traded volume. Needs a universe rule written down before looking, and heavy discounting.

## Pitfalls to keep avoiding

Parameter picking without trial counting; look-ahead and recursive bugs (the lab's causality tests); fees and slippage below what a retail account pays; regime change and decay of published effects; survivorship and fake volume in altcoin universes.

## Honest expectations

A defensible forward net Sharpe for a retail daily long/flat BTC trend rule is roughly 0.5 to 1.0 (a judgment anchored on about 0.8 gross for volatility-targeted long-only BTC in 2018 to 2025 from a promotional source). Expect drawdowns of 20 to 40% and lagging buy and hold in strong bull runs: the edge is smaller drawdowns, not more return. No credible figure for the share of profitable public bots was found.

## Not verified

The BTC-only numbers and sample of the Zarattini paper; current Coinbase fee tiers (page blocked); a Monash project's cost figures; a claim that time-series momentum disappeared after BTC futures launched (abstract only); the AdaptiveTrend preprint (unreliable); the source of a survivorship-bias percentage; and 2026 news items known only from secondary summaries.
