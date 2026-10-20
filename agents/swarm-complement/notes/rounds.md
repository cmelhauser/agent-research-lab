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

## Round 2

Scorecard (round 1): complement_score 0.016 = delta_sharpe 0.057 + 0.5 * delta_dd 0.001 - 0.5 * (max_corr 0.683 - 0.6).
The correlation penalty (-0.041) is what separates it from 0.05; the other criteria pass.

Hypothesis: the 60/20 breakout is the correlated part (the bounce alone is nearly uncorrelated but adds ~0).
A longer entry window (a more significant new high) with a quicker exit shortens holding periods relative to
the slow trend votes, so the daily returns overlap less.

Dev proxy (daily proxy swarm of sma50/100/200, mom30/90/180, sma100+voltarget, 20/10 breakout; it reproduced
round 1's real numbers closely: proxy max corr 0.66 vs 0.68, delta Sharpe 0.067 vs 0.057). Grid of in 30-240 x
out 6-40: the region in 120-240 / out 12-20 is a plateau: max corr 0.54-0.61, delta Sharpe 0.056-0.066, own
Sharpe 1.05-1.13, down-trend Sharpe 0.2-0.6. Chose in 150 / out 15 (corr 0.57, delta Sharpe 0.065, Sharpe 1.13,
down 0.59, 176 dev trades). Rejected: gating breakouts to below an SMA (kills the return), lower bounce
thresholds (negative Sharpe). Only BREAKOUT_IN and BREAKOUT_OUT changed.

## Round 3

Scorecard (round 2): complement_score 0.029 = delta_sharpe 0.034 + 0.5 * 0.002 - 0.5 * 0.012. Round 1 -> 2 traded
0.023 of delta Sharpe for 0.07 of correlation; below 0.6 the correlation buys nothing, so the gain must come from
a source that is both lower in correlation and not lower in delta Sharpe.

Hypothesis: the most correlated swarm agents are the breakout ones (squeeze-breakout, which fires out of quiet
markets). A breakout that only enters when 60-bar volatility is above its 120-day median is a different event
(a move that starts in a loud market), so its correlation falls without losing the fast-entry edge.

Dev proxy (daily proxy swarm + a 20-day breakout agent, trailing-Sharpe gate; absolute delta Sharpe is far
larger than the real 25-agent gate, only the ordering and the correlation are informative): the volatile-regime
filter cut proxy max corr 0.65 -> 0.54 at 60/20 and 0.57 -> 0.49 at 150/15, own Sharpe unchanged (0.93 vs
0.95), delta Sharpe unchanged or higher (esp. 2020+). Went back to 60/20 (the round-1 windows, which had the
higher real delta Sharpe) with the filter; the bounce is unchanged. Rejected: volume-confirmed breakouts
(tiny, noisy gain), shock-bar drift rules (down shocks hurt, up shocks add correlation), day/hour effects.
Dev: Sharpe 0.99, 122 trades, causal. Risk: down-trend Sharpe on dev falls to 0.26 (was 0.5); fewer trades.

## Round 4

Scorecards so far (round: exposure, delta Sharpe, max corr): 1: 0.40, 0.057, 0.683; 2: 0.27, 0.034, 0.612;
3: 0.31, 0.032, 0.572. Delta Sharpe tracked exposure, not the correlation filter: every step that cut
correlation by removing breakouts also removed delta Sharpe, because removed trades were also gate-useful.

Hypothesis: instead of deleting quiet-market breakouts (round 3), keep them at a reduced weight. Correlation
with the (long-biased) swarm falls because the returns are dominated by the full-weight volatile-regime and
bounce trades, while the exposure and return of the fast breakout stay. Also add a chandelier exit
(close 3 vol-units below the highest close since entry), a different kind of exit from the 20-bar low.

Change: breakout now returns a weight (1.0 if entered in a volatile regime, CALM_WEIGHT = 0.25 otherwise);
position = entry size x weight. Chandelier exit added. Windows unchanged (60/20).

Dev proxy (daily proxy swarm, as in round 3; real max corr ran about 0.04 above the proxy in rounds 1 and 3, so
the proxy needs to read <= 0.56): calm weight 0 / 0.2 / 0.3 / 0.5 / 1 gave proxy corr 0.50 / 0.55 / 0.57 /
0.61 / 0.65, proxy exposure 0.19 vs 0.37 (weight > 0), dev Sharpe 1.06-1.16; chandelier raised dev Sharpe
by about 0.05 at every weight. Proxy delta Sharpe is noisy (0.04-0.13) and was not used to choose; the weight
0.25 was set from the correlation target. Rejected on dev: 6-30 bar drop-bounces, pullbacks in uptrend,
up-thrust holds (all noise-level). dev/check_strategy.py: causal, in [0, 1], 233 trades, Sharpe 1.26.
Risk: real max corr may land just above 0.6 (small penalty); delta Sharpe is still unverified.

## Round 5

Scorecard (round 4): 0.037 = delta_sharpe 0.036 + 0.5 * 0.002; max_corr 0.534 is under 0.6, so the penalty is zero and
only delta Sharpe is short (needs about +0.014). Delta Sharpe has followed the agent's own Sharpe and exposure.

Hypothesis: the size was fixed at entry, so risk drifts as volatility changes during a hold. A volatility-managed
position (size = min(1, 0.8 / trailing 60-bar vol) every bar) is a standard, principled way to raise Sharpe without
adding exposure or changing which days the agent is long, so correlation should barely move.

Change: positions() sizes every bar from current volatility instead of the entry volatility. Signals untouched.

Dev proxy (daily proxy swarm + trailing-Sharpe gate, as before; noisy, read the ordering): own Sharpe 1.13 -> 1.21,
proxy delta Sharpe 0.094 -> 0.108, proxy corr 0.56 -> 0.58, down-trend Sharpe about unchanged (0.24 / 0.23).
Dev backtest Sharpe 1.26 -> 1.31 after costs. Tried and not adopted: target vol 0.4-5 (0.8 was best on delta
Sharpe, higher values lose the de-risking), 180-bar vol window (worse than 60), chandelier 2 or 4, exit window
10/30/40 (noisy, no consistent gain), calm weight 0.4-0.5 (proxy corr 0.61-0.62, at the penalty line).
dev/check_strategy.py: causal, in [0, 1]; ruff and pylint clean. Risk: the trade count (position changes) rises
to about 1500 and each resize pays 10 bps; backtest includes it. Real corr may rise by about 0.02 (to about 0.55).

## Round 6

Scorecard (round 5): 0.0368, unchanged from round 4 (0.037): continuous sizing added turnover and no score. Across
rounds 1-5 the real delta Sharpe tracked exposure: unit-weight quiet-market breakouts (round 1, exposure 0.40) gave
0.057; removing them (round 3) 0.032; re-adding at 0.25 (round 4) 0.036. That is a slope of about 0.025 per unit of
calm weight. Real max corr (0.534-0.537) runs about 0.03 above the dev proxy, and the proxy puts calm weight 0.75-1.0
at 0.53-0.54 once the bounce is unsized, so the real value should stay near 0.57-0.58, under the 0.6 penalty line.

Hypothesis: the gain left is in the corr headroom (0.54 -> 0.6), and the bounce, the one source uncorrelated with
the swarm, is being shrunk by the volatility scale exactly when it fires (volatility is highest right after a
washout), while its depth is already measured in volatility units.

Change: (1) CALM_WEIGHT 0.25 -> 0.8; (2) the bounce is no longer multiplied by the volatility scale (only the
breakout is). Position = max(breakout x scale, bounce).

Dev checks (daily proxy swarm, blend metric: Sharpe of 0.7 x swarm + 0.3 x agent minus swarm's, which is far less
noisy than the proxy gate; the gate itself swung by +-0.6 between years and was not used to choose):
0.15/0.3 blend gain +0.146/+0.278 (before: +0.146/+0.292), proxy corr 0.53 (0.51), trades 1051 (was 1568), dev
Sharpe 1.32 after costs. Tried and rejected on dev: bar-pattern reversals (wide-range 4h bar closing in the bottom
15%: positive 6-bar drift in 4 of 5 years, but adds nothing once the bounce is present), fast EMA/momentum rules
(corr 0.6-0.9, no gain), early-trend breakouts (below the 100/200-day mean: worse), longer or shorter bounce holds
(flat). Risk: proxy says higher calm weight is neutral to slightly negative; the bet rests on the real round 1-4
pattern. If real max corr lands above 0.6, each 0.01 costs 0.005.
