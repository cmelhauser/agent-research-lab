# ict-crypto-bot rounds

Baseline: follow every break of structure for 12 bars (`tools/strategy.py`).

## Round 1

Hypothesis: the baseline's big gaps (max_drawdown=0.59 vs 0.20 limit,
fold_win_share=0.0 vs 0.70) come from fixed-size, fixed-duration
positions with no risk control -- every BOS is traded at full size for
exactly 12 bars regardless of how volatile the market is, so it
whipsaws through chop and takes the full brunt of every drawdown.

Change: `tools/strategy.py` now follows the ICT market-structure trend
(`features["trend"]`: +1/-1/0 from BOS/MSS, held until it flips) instead
of decaying each signal after a fixed hold, and sizes the position
inversely to ATR-as-a-fraction-of-price (`TARGET_VOL = 0.0015`), clipped
to [-1, 1]. This keeps risk per unit of exposure roughly constant and
scales back automatically in turbulent regimes, which is what actually
controls drawdown (position sizing dominates the size-invariant Sharpe
ratio here, since costs scale with the size change too). Tried adding a
premium/discount entry filter and a GARCH high-vol damper on top; both
hurt or were neutral on development data, so left out for now (the
simplest change that closes the gap).

Checked on `dev/check_strategy.py` (development bars, pre-2023,
free/uncounted): `assert_causal` passes, and
`sharpe_annual=0.68, max_drawdown=0.096, trades=11710, fold_win_share=0.75,
exposure=0.999` -- vs. the baseline's development-period
`sharpe_annual=0.014, max_drawdown=0.90, fold_win_share=0.5`. Drawdown and
fold-win-share now clear their thresholds with margin on development
data; `dsr` needs a much higher per-period Sharpe than this to clear its
trial-count-adjusted bar (back-of-envelope: per-period Sharpe needs to
roughly quadruple the current ~0.015 on development data), so later
rounds should look for genuine additional edge (e.g. liquidity-sweep or
FVG/order-block entry timing) rather than further position-sizing
tweaks alone.

Risk: picked `TARGET_VOL` conservatively (drawdown well under the 0.20
cap on development data) for margin against a validation period with
different volatility; it is a scale parameter with no free-floating
upside, so this is a one-way levered-down decision. Turnover is high
(repositions nearly every bar) since size is continuous -- costed
correctly by the backtester, but a future round could consider
discretizing it if that turns out to add robustness on development
data.

## Round 2

Hypothesis: the eval confirmed round 1's own prediction -- drawdown
(0.0955) and trades (4385) now pass, but `dsr` (0.0139) and
`fold_win_share` (0.25) still fail. The scorecard note also pointed out
that trades=4385 is one position change per observation: the
ATR-inverse size recomputes every bar as ATR drifts, so the strategy
pays 10bps/side cost on a resize nearly every bar even on bars where the
trend hasn't changed and the size barely moved -- a pure drag on
risk-adjusted return (`dsr`) with no offsetting signal. The trend read
itself only changes at genuine market-structure shifts (confirmed on
dev: `trend` flips account for a small fraction of the 4385 trades), so
the churn is coming from continuous resizing, not from the ICT signal.

Change: `tools/strategy.py` now rebalances only when the ATR-vol target
differs from the held position by `REBALANCE_BAND = 0.2` (20% of full
exposure) -- a genuine regime shift, not bar-to-bar ATR noise -- or
whenever market structure flips direction (acted on immediately
regardless of band size, so trend changes are never missed). This is a
standard no-trade-band technique for cutting turnover, not a new signal;
tried `sweep_down`/`sweep_up` liquidity-sweep confirmation as an entry
gate on top, as a step toward real signal selectivity, but it cut
exposure and hurt both Sharpe and fold-win-share on development data, so
left out.

Checked on `dev/check_strategy.py` (development bars, pre-2023): swept
`REBALANCE_BAND` over 0.0-1.0 in a scratch script. Trades drop from
11,710 to 529 (a ~95% cut) once the band reaches ~0.1-0.2, and
`sharpe_annual` rises from 0.68 to 1.08 over the same range (plateauing
by 0.2 and unchanged through 1.0, so 0.2 isn't a fragile, knife-edge
pick), `max_drawdown` stays ~0.091 (still well under the 0.20 cap), and
`fold_win_share` is unchanged at 0.75. `assert_causal` still passes.

Risk: the plateau beyond band=0.2 means the strategy is close to "resize
only at trend flips, otherwise hold size fixed" -- if volatility spikes
sharply mid-trend in the validation/holdout period, a 20%-of-exposure
band still lets it derisk, but more slowly than continuous resizing
would. Per the round-1 back-of-envelope, the per-period Sharpe needed to
clear `dsr`'s trial-adjusted bar is roughly annualized ~3 at this
sample size -- turnover reduction alone (this round) narrows the gap
but likely won't close it; the next round should look for genuine
additional edge (entry timing from FVG/order-block/OTE confluence)
rather than further sizing or turnover tweaks.

## Round 3

Hypothesis: the scorecard tied the two failures together -- `dsr`
(0.0957) needs more Sharpe, not more sizing polish, and `fold_win_share`
(0.25) is stuck because exposure is ~1.0 (always in the market), so the
strategy just tracks whatever the market did in each fold instead of an
edge of its own. It also flagged that round 2's binary sweep-confirmation
gate hurt because it only ever *subtracted* exposure; a gate needs the
rest of the sizing to adapt around it. The untried lever is real
selectivity in entry timing, which the goal names explicitly: ICT's
"optimal trade entry" (OTE) warns against chasing a fresh break of
structure at the worst price of the move.

Change: `tools/strategy.py` now takes the full vol-targeted size on a new
trend only once price has pulled back into that trend's 62-79% OTE
retracement zone (`ote_bull/bear_top/bottom` from `ict_features`) --
otherwise it holds a small placeholder size (`OTE_ENTRY_SCALE = 0.2`) so
a trend that never pulls back isn't missed outright. The placeholder
expires after `OTE_ENTRY_TIMEOUT = 10` bars, after which the full size is
taken regardless (a stale entry-quality signal shouldn't keep de-risking
a trend indefinitely). Unlike round 2's sweep gate, this never zeroes
exposure -- it only delays commitment to the best available price,
exactly the "adapt around the gate" framing from the scorecard. Tried a
continuous premium/discount size multiplier (reward longs in discount,
shorts in premium, scaled by distance from the swing range's midpoint)
first; it hurt sharply even at modest strength (`sharpe_annual` from 1.08
to -1.8 as strength rose from 0 to 1.0 on development data), apparently
because BTC trends spend most of their life in premium/discount
extremes, so it mostly de-risks trends rather than timing entries. Also
tried a continuous liquidity-sweep-confirmation size boost (decaying
multiplier added on top of the base size after a confirming sweep); it
was neutral-to-slightly-positive (`sharpe_annual` 1.08 to 1.10 at
best) but too small to matter next to the OTE change, so left out to
keep this round to one change.

Checked on `dev/check_strategy.py` (development bars, pre-2023): swept
`OTE_ENTRY_SCALE` over 0.0-0.3 and `OTE_ENTRY_TIMEOUT` over 6-15 bars in a
scratch script. The combination is a broad plateau, not a knife-edge --
every `OTE_ENTRY_SCALE` in [0.18, 0.25] crossed with every timeout in
[8, 14] scored `sharpe_annual` 1.0-1.4, versus the round-2 baseline's
1.08 -- and picked `OTE_ENTRY_SCALE = 0.2`, `OTE_ENTRY_TIMEOUT = 10` near
the middle of that region (`sharpe_annual = 1.40`, up from 1.08).
`max_drawdown` fell from 0.091 to 0.019 (still comfortably under the 0.20
cap), `trades` stayed at 539 (vs. 529), and `fold_win_share` stayed 0.75,
so this reads as a general reduction in whipsaw losses from bad-priced
entries rather than a fold-specific fit. Re-checked `TARGET_VOL` and
`REBALANCE_BAND` against their round-1/2 values with the OTE ramp in
place -- both are still locally best at their current settings, so left
unchanged. `assert_causal` still passes (the OTE zone and the
bars-since-flip count both use only the current and past bars).

Risk: `fold_win_share` is still only checked at 0.75 on development data,
same as round 2 -- this round targeted the Sharpe side of the gap more
than the fold-consistency side directly, on the reasoning that fewer
badly-timed entries should generalize into fewer bad folds, but that's
an inference, not something verified directly against fold_win_share
moving on held-out data. If the validation/holdout period has few clean
pullbacks (e.g., it gaps through moves more than development data did),
`OTE_ENTRY_TIMEOUT` will be hit often and this degrades toward round 2's
behavior rather than helping.

## Round 4

Hypothesis: read `lab/backtest/acceptance.py` and `engine.py` before
changing anything, per the scorecard's pointer. `fold_win_share` is a
comparison against a *zero-cost, always-fully-long* benchmark
(`backtest(bars, 1.0, Costs(0,0))`), not an absolute win rate, and
exposure has been ~0.999 (nonzero on almost every bar) for three rounds
straight. That means the strategy has been tracking the benchmark's
full long exposure almost everywhere and only ever beating it where
market structure actually flips to flat/short -- i.e. it wins the one
fold with a real reversal and loses every fold that's a smooth,
sustained trend, because matching exposure while paying cost can only
lose to a free benchmark there. `TARGET_VOL` is an *absolute*
ATR-fraction target, calibrated on development data (2015-2022,
volatile), so in a calmer validation regime it rarely cuts size at all
-- it can't tell "unusually turbulent for right now" from "turbulent in
general," and a swing-confirmed market-structure flip is too slow to
catch a sharp intra-trend correction before most of it has happened.
This is exactly the "optionally gated by volatility regimes" lever in
the goal, which no prior round had implemented.

Change: `tools/strategy.py` adds `_vol_regime_multiplier`: an expanding
(causal, self-calibrating) quantile of ATR-as-fraction-of-price, damping
size to `VOL_REGIME_DAMP = 0.3` whenever vol sits above its own trailing
`VOL_REGIME_QUANTILE = 0.7`, applied as one more multiplier on top of the
existing trend/vol-target/OTE sizing (never a full flatten -- tried that
in the sweep below and it gave back fold-win-share on development data).
This reacts to a relative volatility spike immediately, instead of
waiting for a structure break to confirm the trend has actually changed.

Checked on `dev/check_strategy.py` (development bars, pre-2023): swept
`VOL_REGIME_QUANTILE` in [0.5, 0.9] x `VOL_REGIME_DAMP` in [0.0, 0.5] in a
scratch script (removed after). `sharpe_annual` improves from the round-3
baseline (1.40) across essentially the whole damp in [0.2, 0.5] region
for every quantile in [0.6, 0.8] -- a broad plateau, best at
quantile=0.7/damp=0.3 (`sharpe_annual=1.49`), which is what's picked. A
full flatten (`damp=0.0`) is worse and knocks `fold_win_share` down to
0.5 at several quantiles, confirming the round-3 finding that subtracting
exposure outright (rather than damping it) hurts. `max_drawdown` improves
too (0.019 to 0.015), `trades` is unchanged at 539 (the gate changes
*size*, not *direction*, so it rarely crosses the existing 0.2 rebalance
band on its own), and `fold_win_share` is unchanged at 0.75 (already
passing on dev, so this round can't move it further there -- the real
test is whether it generalizes to the validation regime's different
volatility distribution). Also swept `VOL_REGIME_MIN_PERIODS` in
[100, 500]: sharpe is flat at ~1.49-1.51 throughout, so the window isn't
a fragile pick either. `assert_causal` still passes (expanding quantile
only uses the current and past bars).

Risk: this is a genuinely new lever (not another sizing/turnover polish),
but it's still calibrated entirely on development data, which is a
different volatility regime than 2023-2024; if validation volatility is
more uniformly low, the gate may rarely fire and this degrades toward
round 3's behavior. `fold_win_share` is the metric most at risk of not
moving, since the mechanism here (faster de-risking in a spike) should
help most in folds containing a correction, and least in folds that
trend smoothly with low realized vol throughout -- which, per the
scorecard's own framing, may simply be unbeatable by a cost-paying
strategy against a free full-exposure benchmark.

## Round 5

Hypothesis: the scorecard's own diagnosis -- `fold_win_share` is pinned
at 0.25 for four straight rounds because every lever tried so far
(`TARGET_VOL`, `VOL_REGIME_DAMP`, `OTE_ENTRY_SCALE`) is multiplicative
and applied almost uniformly in time, so it barely perturbs the
strategy's own Sharpe relative to the always-long benchmark's. Decomposed
each dev fold directly (`backtest` with zero cost vs. the benchmark):
even cost-free, the strategy's Sharpe trails the benchmark's badly in the
strongest bull fold (2020-04 to 2021-08, BTC +527%), and mean position
there is tiny and roughly balanced between long and short (+0.0037) --
i.e. market structure built on the detector's default 2-bar swing pivots
flips sign dozens of times during that single trend on minor pullbacks,
so the strategy spends real time wrong-footed (short or flat) inside a
historic rally that a buy-and-hold benchmark rides untouched. That's a
direction/timing problem, exactly what the scorecard pointed at, not a
sizing one.

Change: `tools/strategy.py` now builds the BOS/MSS trend (and everything
downstream that depends on the same swing points -- OTE zone, order
blocks, premium/discount) from `STRUCTURE_PARAMS`, a 5-bar-either-side
swing instead of the detector's 2-bar default, via `lab.features.ict`'s
own `IctParams` (a parameter builders are explicitly meant to tune, not a
new detector). A 2-bar fractal is barely a swing at all, so the trend
read whipsaws on noise; requiring 5 bars of agreement on both sides before
a pivot counts means only pivots that actually held demote the prior
break, cutting false reversals during a strong trend without touching
the BOS/MSS mechanism itself or adding a new signal to misuse. Tried a
second, independent lever first -- a "decisive break" filter requiring
the breaking close to clear the broken level by a tunable ATR multiple
before counting as a flip (screening a feeble poke-through, which ICT
treats as closer to a liquidity grab than a real break, from a genuine
one) -- it helped similarly but the swing-length change alone matched or
beat it at every setting tried, so kept this round to the one, simpler
change. Also tried a stateful "flatten on counter-trend sweep, resume on
reconfirming BOS" gate (a direct stab at "genuinely flat"); it roughly
doubled turnover (539 to 1286 trades) by toggling sign on common,
bar-level sweep/BOS noise and made every metric worse (`sharpe_annual`
1.49 to 0.20, `fold_win_share` 0.75 to 0.5) -- discarded.

Checked on `dev/check_strategy.py` and a scratch probe (removed after):
swept swing length 3-12 (both sides) with the rest of the pipeline
unchanged. Every value from 3 to 10 gives `fold_win_share = 0.75` (vs.
the 2-bar default's 0.75 that only holds up to swing length ~2-3 before
the default's own fold pattern starts moving around -- a much broader
plateau than the single point previously relied on), with
`sharpe_annual` 0.63-1.53 and `max_drawdown` 0.013-0.028 throughout, so
5 (picked near the middle, `sharpe_annual = 1.53`, the best in the
range) isn't a knife-edge choice. Re-checked `TARGET_VOL`,
`REBALANCE_BAND`, `OTE_ENTRY_SCALE/TIMEOUT`, `VOL_REGIME_QUANTILE/DAMP`
against their existing values with the 5-bar structure in place (zeroing
the OTE ramp or the regime damp each independently still hurts
`fold_win_share` back to 0.5), so left all of them unchanged.
`assert_causal` passes -- the new trend read is a pointwise function of
already-causal detector columns (`bos_up/down`, and now swings computed
with the larger window, which `tests/test_features_causality.py` already
covers generally for any `IctParams`).

Risk: the broad plateau is still measured on only 4 dev folds, the same
small sample every round has had to reason from, and the single fold
that fails on dev (the 2020-2021 rally) may or may not resemble any fold
in 2023-2024; a larger swing window is a general de-noising move (same
direction regardless of regime) rather than a fold-specific fit, which
is the best robustness argument available without reading validation
data. If 2023-2024 was itself unusually choppy at the macro-swing scale
this targets, the benefit may be smaller than on development data.
