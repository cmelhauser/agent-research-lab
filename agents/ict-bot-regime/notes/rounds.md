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

## Round 6

Hypothesis: before touching the strategy, worked out `dsr`'s exact
mechanics from `lab/backtest/acceptance.py` and `metrics.py`, since the
scorecard's "50-80% more Sharpe" framing is an approximation. The trial
variance that sets the deflated-Sharpe bar is `var(history + [this
round's Sharpe])`, so a single much-larger attempt inflates its own
denominator almost 1-for-1 (verified numerically: holding the five prior
rounds' Sharpes fixed and solving for the Sharpe needed this round, the
gap between "achieved" and "required" never closes, even at absurd
Sharpe levels, because the new value dominates its own variance
estimate). The practical implication is that no single round can clear
`dsr` by raw Sharpe alone when the trial history is this short and
low-variance; the right target is the largest *genuine, broadly robust*
per-period Sharpe improvement, same direction as every prior round, not
a number chosen to hit 0.95.

Looked for that improvement in what hasn't been tried: order-block
mitigation as an early exit (no effect -- breaches of the active same-
direction order block are rare, ~20 bars out of 11,724 on dev, and the
0.2 rebalance band absorbs most of that anyway), adding active FVGs as
an alternate OTE-style entry-quality zone (negligible, FVGs and OTE
zones overlap too much to add information), and a liquidity-sweep-
confirmation size boost per round 3's note (made every variant worse on
dev this time, discarded). The lever that worked: the existing BOS/MSS
trend read is purely local (flips on the nearest `STRUCTURE_SWING`-bar
swing), so a correction inside a much larger trend can trip a local MSS
and flip the position against months of higher-timeframe direction --
exactly the 2020-04/2021-08 fold that has lagged the benchmark for two
rounds straight. `tools/strategy.py` adds `_macro_trend_multiplier`: a
long-run EMA of price (`MACRO_TREND_SPAN` bars) gives a higher-timeframe
bias, and whenever the local trend disagrees with it, size is damped to
`MACRO_TREND_DAMP` -- the position-sizing analogue of ICT's top-down
read (check the higher timeframe before trusting a lower-timeframe
break), applied as one more multiplier so it discounts, never overrides,
local structure.

Checked on `dev/check_strategy.py` and a scratch sweep (removed after):
swept `MACRO_TREND_SPAN` over 500-2000 bars x `MACRO_TREND_DAMP` over
0.1-0.4 -- every combination in that whole range improved `sharpe_annual`
over the round-5 baseline (1.53), and every one also lifted
`fold_win_share` from 0.75 to a clean 1.00 (all four dev folds now beat
the always-long benchmark, including the 2020-2021 fold that has failed
since round 3). This is a genuinely broad plateau in both parameters at
once, not a single peak -- picked `MACRO_TREND_SPAN = 1000`,
`MACRO_TREND_DAMP = 0.2` near the middle (`sharpe_annual = 1.615`,
`max_drawdown = 0.0084`, down from 0.0126, `trades = 270`, down from 274
-- comfortably above the 100 floor and barely changed, since this only
scales size, not direction). Caught and fixed a NaN-handling bug during
the sweep (`np.sign(nan) != 0` is `True` in numpy, which would have
misfired the gate during the `MACRO_TREND_SPAN`-bar warmup); re-ran the
sweep after the fix and the plateau held, so the result isn't an
artifact of that bug. `assert_causal` passes (the EMA and the comparison
use only the current and past closes). Re-checked all prior parameters
(`TARGET_VOL`, `REBALANCE_BAND`, `OTE_ENTRY_SCALE/TIMEOUT`,
`VOL_REGIME_QUANTILE/DAMP`, `STRUCTURE_SWING`) with the macro gate in
place; none moved enough to justify changing them.

Risk: `MACRO_TREND_SPAN = 1000` bars is about 5.5 months of 4h data --
long enough to need real history before it engages (NaN, so `1.0`
multiplier, until then), and the dev period's folds are multi-year, so
the gate has limited opportunities to prove itself independently in
each one. The mechanism is symmetric and direction-agnostic (it only
ever discounts disagreement, long or short, never adds a new entry
signal), which is the best robustness argument available without
reading validation data, but a validation/holdout period with faster
regime changes than development's multi-year trends could see this gate
engage less often or more often than intended.

**Round 6 held-out result (do not repeat this approach):** the macro
EMA gate raised dev `fold_win_share` to 1.00 and dev `sharpe_annual` to
1.615, but on the actual scoring data it collapsed `dsr` from 0.4391
(round 5) to 0.0096, `sharpe_annual` from 1.827 to 0.263, and
`fold_win_share` from 0.75 (PASS) to 0.25 (FAIL); `trades` also dropped
from 102 to 97 (FAIL). The broad dev plateau across
`MACRO_TREND_SPAN`/`MACRO_TREND_DAMP` did not protect against this --
the lesson is that a single long-span EMA regime filter, however broad
its plateau looks on development history, is still fit to the specific
shape of the development-era rally (one long, smooth bull run) and does
not generalize to a differently-shaped validation/holdout period. A
"broad plateau on dev" is necessary but not sufficient evidence of
robustness for a *regime-level* overlay the way it was for round 5's
swing-pivot de-noising, which is a property of the detector mechanics
themselves rather than a filter calibrated against one long price path.

## Round 7

Hypothesis: round 6 regressed badly on held-out data (`dsr` 0.4391 ->
0.0096, `fold_win_share` 0.75 PASS -> 0.25 FAIL) despite a broad
development-data plateau, because `_macro_trend_multiplier` is a
slow, regime-level filter calibrated against the shape of one long
development-era rally, not a general improvement to how the ICT
detectors themselves work (unlike round 5's swing-pivot de-noising,
which held up).

Change: removed `_macro_trend_multiplier`, `MACRO_TREND_SPAN`, and
`MACRO_TREND_DAMP` entirely from `tools/strategy.py`, returning
`positions()` to round 5's `trend * scale * ramp * regime` (no macro
term), and trimmed the module docstring paragraph describing the macro
gate. This is a pure revert to round 5's best-measured configuration;
no new lever was added. Looked for a further improvement in the same
spirit as round 5 (detector mechanics rather than a price-history-fit
overlay) but did not find one with a robustness argument independent of
development-period price action, per this round's instructions, so
submitted the revert alone rather than risk a second regression.

Checked on `dev/check_strategy.py`: `assert_causal` passes, and
metrics are back to exactly round 5's recorded values --
`sharpe_annual=1.532, max_drawdown=0.0126, trades=274,
fold_win_share=0.75, exposure=0.997`. Ran `ruff check` and
`pylint --recursive=y` on `agents/ict-crypto-bot`: both clean
(ruff: no findings; pylint: 10.00/10).

Risk: this is a known-good configuration (round 5 scored `dsr=0.4391`,
passing drawdown/trades/fold_win_share, failing only `dsr` itself by a
wide margin that prior rounds' trial-variance analysis suggests needs a
genuinely new, general source of edge rather than another sizing
overlay) -- the risk is only in not finding that edge this round, not in
the revert itself.

## ict-bot-regime round 1

This agent is a clone of ict-crypto-bot (notes above are inherited
history); its own goal is stricter about *architecture*, not just
metrics: sizing must come from volatility targeting/a regime gate,
*direction* must come from a higher-timeframe bias built by resampling
the 4h bars, and ICT detectors may only time entries. The inherited
`tools/strategy.py` still used the *local* 4h BOS/MSS trend as direction
(sizing/entry-timing only) -- the wrong layer decides direction for this
agent's stated goal, even though it scored well for the sibling agent.

Change: rewrote `tools/strategy.py` around `_position_pipeline`, which
composes three switchable layers -- `_vol_regime_multiplier`/`TARGET_VOL`
(size), `_build_htf_trend` (direction: resamples the 4h bars into
complete `HTF_RULE` candles, reads *their* BOS/MSS trend, and maps each
candle's trend back onto the 4h bars that follow it, strictly after that
candle's own `available_at` so a bar never reacts to the candle it is
still forming), and `_entry_ramp`'s OTE pullback (timing only, keyed to
whichever direction the higher-timeframe bias names). `positions()` is
the full composition; `ablations()` returns `no_regime`/`no_htf`/`no_ict`,
each forcing one layer's flag off through the same `_position_pipeline`
so there's one implementation, not drifting copies.

Checked on `dev/check_strategy.py` (development bars, pre-2023,
free/uncounted): `assert_causal` passes for `positions()` and all three
ablation functions. A first pass with `HTF_RULE="1D"` (a full calendar
day) gave a clean top-down read (`sharpe_annual=1.53`, `fold_win_share
=1.0` at the best band) but only ~15 bias flips/year on development
data -- extrapolated to the ~2-year validation window (dev trades scaled
by bar count) that is roughly 40 trades, far short of the 100 floor, and
no `REBALANCE_BAND` could make up the difference without destroying
`fold_win_share` (every band tried under 1D either stayed far below 100
trades or collapsed `fold_win_share` toward 0.25-0.5 by letting through
ATR noise instead of genuine bias changes). Grid-searched `HTF_RULE`
(8h/12h/1D/2D) x `HTF_SWING` x `REBALANCE_BAND` x `OTE_ENTRY_SCALE` x
`VOL_REGIME_QUANTILE/DAMP` on development data for configurations with
dev trades extrapolating to >=100 over a 2-year window, `fold_win_share
>= 0.7`, and `max_drawdown <= 0.2`; picked `HTF_RULE = "8h"` (two 4h
candles -- still a genuine resample, just a faster one),
`HTF_SWING = 2`, `REBALANCE_BAND = 0.18`, `OTE_ENTRY_SCALE = 0.10`,
`VOL_REGIME_QUANTILE/DAMP = 0.6/0.2`. Local sweeps around each of these
(band +-0.02, ote_scale +-0.05, vol-regime quantile/damp pairs, OTE
timeout 5-20, local `STRUCTURE_SWING` 2-7) show a broad region scoring
`sharpe_annual` 0.9-1.4 and `fold_win_share` 0.75 rather than a single
spike, though `fold_win_share` itself is a coarse 4-value metric on only
4 dev folds and flips between 0.5 and 0.75 within a few hundredths of
the band -- read that flip as metric coarseness, not proof of a knife
edge. Final picked values: `sharpe_annual=1.297`, `max_drawdown=0.015`,
`trades=294` (dev, ~110 extrapolated to validation length),
`fold_win_share=0.75`. Confirmed each `ablations()` entry scores a lower
`sharpe_annual` than `positions()` on development data (`no_regime`
-0.09, `no_htf` 0.88, `no_ict` 0.60, vs. 1.30 for the full strategy) and
passes `assert_causal`. `ruff check`/`ruff format --check` clean;
`pylint` is configured to skip `agents/ict-bot-*` in `pyproject.toml`
(swarm clones), so it reports nothing for this path by design.

Risk: the trade-count floor is the biggest open risk -- it was never
directly measurable on development data (the eval counts validation-
period trades, not development trades), so the >=100 estimate is an
extrapolation from development-period turnover, which could be wrong if
the validation period's volatility/flip-rate differs. `HTF_RULE="8h"` is
only 2x the entry timeframe, which weakens how "higher" the timeframe
bias really is relative to the ICT top-down ideal (a full day flips too
slowly to pass `trades` at all, per the sweep above) -- a real
architectural tension between this agent's trade-count floor and its
own "higher-timeframe bias" framing that a daily/weekly bias can't
resolve without also solving the turnover problem some other way (a
later round could look at genuinely higher-frequency, still-legitimate
entry/exit events -- e.g. liquidity sweeps or order-block retests inside
a stable bias -- rather than relying on bias flips and vol-regime
crossings for trade count, which is what all of this round's tuning
pressure went toward instead).

## Round 2

Hypothesis: round 1 scored `dsr=0.075` (needs 0.95) and `fold_win_share
=0.50` (needs 0.70), down from dev's `0.75`, despite `max_drawdown`
having wide headroom (0.049 of the 0.20 cap). Before chasing that
headroom, checked whether it was actionable: `exposure` is already
~0.997 (the strategy is at full absolute notional on almost every bar),
and the position is hard-clipped to [-1, 1], so there is no room left to
size up further -- the headroom reflects that the strategy is usually
*right enough, often enough* to avoid big drawdowns while fully
invested, not that it is under-sized. Tried two direct generalization
levers on development data first and rejected both: (1) re-arming the
OTE entry ramp on every local confirming BOS instead of only on HTF bias
flips, to add more genuinely ICT-timed trades within a stable regime --
hurt `sharpe_annual` and `fold_win_share` at every `HTF_RULE` tried
(8h/12h/1D); (2) widening `HTF_SWING` the way round 5 widened the
*local* structure swing (one of the few changes in this family that
held up out of sample) -- no plateau, worse at every value above 2.
Neither is in the diff.

Change: `tools/strategy.py` replaces the hand-rolled ATR-expanding-
quantile regime gate with a causal GARCH(1,1) variance-regime gate
(`_garch_regime_multiplier`, `lab.research.regime.garch_variance` +
`high_vol_flags`, refit on an expanding window). This is the other named
option in the goal's own architecture ("causal volatility targeting *or*
a GARCH regime filter sets the size") rather than a new layer, and the
substitution has a specific generalization argument the ATR-quantile
version lacked: GARCH's variance forecast is a model of the market's own
current turbulence relative to its recent conditional variance, whereas
an expanding quantile of raw ATR keeps comparing today's ATR to whatever
absolute level of chop happened to dominate the (specific, non-
stationary) history seen so far. `TARGET_VOL`-based vol targeting is
untouched; this only replaces the discrete high-vol damp on top of it.

Checked on `dev/check_strategy.py` (development bars, pre-2023):
`assert_causal` passes for `positions()` and all three `ablations()`
entries, each of which still scores lower `sharpe_annual` than the full
strategy (`no_regime=-0.09`, `no_htf=0.71`, `no_ict=0.51`, vs.
`positions()=1.32`). Swept `GARCH_QUANTILE` in [0.5, 0.9] x `GARCH_DAMP`
in [0.0, 0.5] in a scratch script (removed after): `fold_win_share=0.75`
(matching round 1's dev value) holds across a broad rectangle --
`GARCH_QUANTILE` in [0.7, 0.8] x `GARCH_DAMP` in [0.26, 0.38] -- not a
single point, and `sharpe_annual` rises smoothly across that rectangle
from round 1's dev baseline (1.297) to a plateau around 1.32-1.33; picked
`GARCH_QUANTILE=0.75`, `GARCH_DAMP=0.3` near its middle
(`sharpe_annual=1.324, max_drawdown=0.0153, trades=294,
fold_win_share=0.75`). Timed the GARCH refit (`refit_every=250`): ~1.6s
for a full run over 11,724 dev bars, ~6s for the 6 `assert_causal` runs
combined -- comfortably inside the 900s eval timeout even scaled to the
larger dev+validation bar count the eval uses. `ruff check`/`ruff format
--check` clean.

Risk: this still only targets the *mechanism* behind the regime gate's
generalization, not fold_win_share directly -- dev's `fold_win_share`
is unchanged at 0.75 (it was already passing there), so there is no
direct dev evidence this closes the validation gap, only the indirect
argument that a relative-to-itself GARCH forecast should track regime
shifts more consistently across differently-shaped periods than an
absolute ATR quantile. `dsr` needs roughly a multiple of the current
per-period Sharpe (per round 1-6's trial-variance analysis for the
sibling agent); a size-layer substitution with a broad dev plateau is
the lowest-risk kind of change available (same role, same place in the
pipeline, not a new regime-level overlay fit to one price path, which is
exactly what collapsed out-of-sample for the sibling agent's round 6),
but it is still a modest, not transformative, change -- if GARCH's MLE
refit behaves very differently on the validation period's volatility
shape than on development's, this could underperform the ATR-quantile
version it replaced.

## Round 3

Hypothesis: the scorecard's own diagnosis is the clearest lead yet --
`exposure` is identical to sixteen digits between round 1 (ATR-quantile
regime gate) and round 2 (GARCH regime gate), which means the regime
*multiplier* was never actually firing in either round, regardless of
which formula computed it. `lab.research.regime.high_vol_flags` (used by
round 2's `_garch_regime_multiplier`) flags "high vol" by an *expanding*
quantile over the gate's *entire* history since inception. `bars` passed
to `positions()` spans development *and* validation together
(`dev.training_bars`), and development includes BTC's 2020-2022 era --
far more volatile than 2023-2024. Once that era sits inside an
ever-growing expanding window, it permanently sets the "top quantile"
bar, and no calmer later period (including all of validation) can ever
again clear it, so the gate silently stops doing anything well before
the scored period starts. That is a structural bug in how "high vol" is
defined, not a parameter to retune.

Change: `tools/strategy.py` replaces the expanding quantile with a
bounded trailing `REGIME_WINDOW` (2190 bars, ~1 year of 4h bars) rolling
quantile, computed directly from `garch_variance`'s causal forecast
(`lab.research.regime.high_vol_flags` itself can't be edited -- it lives
in the protected harness -- so the threshold is now computed inline).
This keeps "high vol" meaning "unusual for the last year," which can
still fire in a calm 2023-2024 period if *that* period has its own local
spikes, instead of "unusual for all of BTC's history," which effectively
never fires once a single violent era is in the lookback. `TARGET_VOL`
(the absolute ATR-based vol target) is untouched -- first tried making it
self-relative too (a rolling median baseline instead of a fixed
constant), but that cratered every dev metric (`sharpe_annual` 1.32 to
-0.01, `max_drawdown` 0.015 to 0.81): an absolute vol target is an
intentional risk budget that must keep damping through a *sustained*
high-vol stretch (e.g. a crash), whereas a self-relative baseline adapts
to a new, elevated "normal" and stops damping exactly when the risk
control is needed most. Reverted that part; only the regime gate's
window is bounded.

Checked on `dev/check_strategy.py` plus a scratch causality/ablation
script (removed after): `positions()` matches round 2's dev numbers
almost exactly (`sharpe_annual=1.322` vs 1.324, `max_drawdown=0.0153`,
`trades=294`, `fold_win_share=0.75`, `exposure=0.997`) -- expected, since
development mostly predates the point where expanding- and
trailing-window quantiles diverge, so this is correctly a no-op on dev
and the real effect is specifically on how the gate behaves once the
validation period is reached. `assert_causal` passes for `positions()`
and all three `ablations()` entries (a trailing rolling window depends
only on the bars already inside it, same causality argument as the
expanding window it replaced). Each ablation still scores a lower
`sharpe_annual` than `positions()` (`no_regime=-0.09`, `no_htf=0.39`,
`no_ict=0.52`, vs. `1.32`). `ruff check`/`ruff format --check` clean;
pylint is configured to skip this agent's path (swarm clone), per round
1's note.

Risk: this directly fixes the one mechanism the scorecard could prove
was broken (bit-identical exposure across two different gate formulas),
but it's still unverifiable on dev whether the gate now fires usefully
during 2023-2024 specifically, since dev ends before that period and the
agent can't read it. If validation volatility never spikes relative to
its own trailing year either, this degrades toward round 1/2's behavior
rather than helping; if it does spike, the gate should now actually damp
instead of staying permanently saturated at 1.0, which is the structural
precondition for sizing, drawdown and fold consistency to vary at all --
but it is not itself a new source of edge, so `dsr`'s much larger
required-Sharpe gap (per round 1-2's trial-variance analysis) may still
need a genuinely new signal in a later round if this alone isn't enough.
