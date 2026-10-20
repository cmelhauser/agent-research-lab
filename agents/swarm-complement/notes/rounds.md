# swarm-complement rounds

Baseline: long above the 200-bar average, volatility-sized (`tools/strategy.py`).

## Round 1

Hypothesis: the swarm's trend agents are slow (100-200 day) and lose in 60-day downtrends, so a faster breakout
plus a rule that earns in washouts should be less correlated and not lose in downtrends.

Change: replaced the 200-bar trend baseline with (a) a 60/20-bar Donchian breakout and (b) a capitulation
bounce (close more than 2 vol-units below the 180-bar high, hold until healed to 0.5 or 36 bars), union of the
two, size fixed at entry as 0.8 / annualised vol (cap 1).

Dev checks (daily-resampled, 2017-2022; proxy swarm of sma50/100/200, mom30/90/180, sma100+voltarget):
baseline Sharpe 1.10, down-trend 0.0, proxy max corr 0.83. New: Sharpe 1.15-1.18, down-trend +0.34, proxy
max corr 0.53, 232 trades, positive in every year including 2022 (+0.1; baseline -1.0). Tried and rejected:
pure mean reversion (z-score, Sharpe < 0.2), pullback-in-uptrend (negative), bounce alone (too few trades,
<30 on validation likely), hour-of-day effects (weak, unstable). dev/check_strategy.py passes (causal, range).
Risk: bounce part has few events; down-trend Sharpe on validation is unknown.
