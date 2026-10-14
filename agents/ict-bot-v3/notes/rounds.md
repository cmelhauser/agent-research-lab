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

## Round 1 (ict-bot-tuned, forked from ict-crypto-bot's round-7 state)

Hypothesis: this variant's goal adds one concrete, unmet requirement on
top of the parent's -- `ablations()` in `tools/strategy.py`, proving each
sizing layer earns its place -- while the inherited strategy itself
(`STRUCTURE_SWING=5`, `TARGET_VOL=0.0015`, `REBALANCE_BAND=0.2`,
`OTE_ENTRY_SCALE/TIMEOUT=0.2/10`, `VOL_REGIME_QUANTILE/DAMP=0.7/0.3`) is
already the result of 7 rounds of search, including one documented
held-out regression (round 6's macro-EMA regime filter). Before adding
`ablations()`, re-tested two candidate parameter changes the goal names
explicitly (ATR length, displacement threshold) to see if either closes
part of the `dsr` gap without repeating round 6's mistake.

Change: added `ablations()` (required by the goal) by refactoring
`positions()` into a shared `_positions(bars, drop=frozenset())` pipeline,
where `drop` names one of `LAYERS = ("ict", "vol_target", "ote",
"regime", "band")` to switch off; `ablations()` returns
`{"no_ict": ..., "no_vol_target": ..., "no_ote": ..., "no_regime": ...,
"no_band": ...}`, each the full pipeline minus exactly one multiplicative
term, so there's no separately-maintained approximation of the real
strategy to drift out of sync. Did not change `STRUCTURE_SWING`,
`TARGET_VOL`, `REBALANCE_BAND`, or the OTE/regime parameters: swept
`atr_n` in {14, 20, 28, 42, 50} (the detector parameter the goal calls
out for cutting cost drag, on the theory a smoother vol estimate rebalances
less) crossed with `REBALANCE_BAND` in {0.2, 0.3, 0.4} -- every
alternative scored a lower dev `sharpe_annual` than the current
`atr_n=14, band=0.2` (1.53), so left unchanged. Also re-tried round 5's
"decisive break" idea (require the breaking close to clear the level by
`mult x ATR`, using `displacement_atr`'s spirit) at `mult` in {0.1, 0.25,
0.5, 0.75, 1.0}: every value scored markedly worse (`sharpe_annual` 0.3-1.0
vs. 1.53, `fold_win_share` dropping to 0.5 at the larger multiples) --
same conclusion round 5 reached (redundant with, and worse than, the
existing swing-width filter), so not added.

Checked on `dev/check_strategy.py` (development bars, pre-2023, free):
`assert_causal` passes; `positions()` is numerically unchanged after the
refactor (`sharpe_annual=1.5321, max_drawdown=0.0126, trades=274,
fold_win_share=0.75`, identical to pre-refactor). Extended
`check_strategy.py` to also run every `ablations()` entry through
`dev_report` and flag any that doesn't score strictly below the full
strategy's `sharpe_annual`; all five currently do, with real margin:
`no_ict=0.81`, `no_vol_target=0.46`, `no_ote=1.33`, `no_regime=1.43`,
`no_band=0.77`, vs. the full strategy's `1.53` -- consistent with prior
rounds' finding that each layer helps, now checked automatically rather
than only in notes. `ruff check`, `ruff format --check`, and the ATR/band
and decisive-break sweep scripts were run from `agents/ict-bot-tuned/dev/`
and deleted afterward; `pylint` doesn't check this path (`pyproject.toml`
ignores `agents/ict-bot-*` as an intentional swarm-clone duplicate, ruff
still covers it).

Risk: this round found no new per-period-Sharpe edge, only the required
`ablations()` plumbing and confirmation that the two detector-parameter
levers the goal names (ATR length, displacement threshold) don't help
here -- consistent with the parent's 7-round search but leaving the
large `dsr` gap unaddressed by this round specifically. The
`ablations()` evidence is still a development-data proxy, since builders
can't read the validation period directly; if a layer's dev-data margin
doesn't hold on validation, the goal's "must score lower" proof could
fail there even though it holds here.

## Round 2

Hypothesis: the round-1 scorecard passed drawdown (0.0376 vs 0.20),
trades (102) and fold_win_share (0.75) with wide margin but failed `dsr`
(0.4440), and flagged that `exposure` (fraction of bars with a nonzero
position) sits at 0.998 -- effectively always invested -- while
drawdown has a lot of unused budget, with the explicit warning that
*larger* size doesn't by itself raise Sharpe. Probed this directly on
dev data: mean absolute position is only ~0.019 (median ~0.015) because
`TARGET_VOL=0.0015` is far below the market's typical
ATR-as-fraction-of-price (~0.02), and a sweep confirmed raising
`TARGET_VOL` toward that level actually *lowers* dev Sharpe sharply while
blowing through the drawdown budget (confirming the warning -- not
pursued further). `STRUCTURE_PARAMS` was still symmetric
(`swing_left == swing_right == 5`, round 5's choice); re-examining the
mechanism, what actually proves a swing pivot is real is price rolling
back over it *afterward* (the right-side bars), not how much history
preceded it on the left -- a pivot early in a fresh leg has little
left-side room no matter how genuine the reversal, so symmetric
confirmation discards real early pivots without filtering any extra
noise, an unexamined asymmetry in a lever the goal names directly
("swing widths").

Change: `tools/strategy.py` splits `STRUCTURE_SWING` into
`STRUCTURE_SWING_LEFT = 2` (the detector's minimal left-side width) and
`STRUCTURE_SWING_RIGHT = 7` (a wider right-side confirmation window),
feeding both into `IctParams` as before. This keeps the same BOS/MSS
mechanism and the same "demand real follow-through" logic as round 5,
just confirmed on the side of the pivot that is actually evidence of a
reversal instead of symmetrically.

Checked on `dev/check_strategy.py` plus a scratch sweep (written under
`dev/`, deleted after): swept `swing_left` in [2,4] x `swing_right` in
[4,12] -- every combination with `swing_left=2` or `3` and `swing_right`
in [4,10] scored a dev `sharpe_annual` of 1.51-1.67, a broad plateau
clearly above the round-5 symmetric baseline's 1.53, while `swing_left`
beyond ~5 degrades sharply regardless of `swing_right` (confirming the
mechanism: the left side needs only enough bars to define a local
extremum, not a long one). Picked `(2, 7)` near the middle of the best
region (dev `sharpe_annual=1.666`, `max_drawdown=0.0178`, `trades=303`,
`fold_win_share=0.75` -- all through their floors/ceilings with margin).
Re-ran `check_strategy.py`'s full ablation check with the new params:
`assert_causal` passes, and every one of `no_ict` (0.81), `no_vol_target`
(0.63), `no_ote` (1.54), `no_regime` (1.58), `no_band` (0.95) still
scores strictly below the full strategy's 1.67, so every layer still
earns its place after this change. `ruff check` and `ruff format --check`
are clean; `pylint` has no output on this path (excluded in
`pyproject.toml`, per round 1's note).

Risk: this is still calibrated on development data only (builders can't
read validation data); the broad plateau across both `swing_left` in
[2,3] and `swing_right` in [4,10] is the robustness argument available
without it, in the same spirit as round 5's (accepted) swing-width
change rather than round 6's (rejected) regime-level overlay fit to one
price path. `TARGET_VOL` was re-confirmed, not changed -- the large
unused drawdown budget is a property of this low-turnover, vol-targeted
design, not unspent edge, so a future round should keep looking for
signal-to-noise improvements rather than size increases.

**Round 2 held-out result (do not repeat this approach):** the
asymmetric swing (`swing_left=2, swing_right=7`) raised dev
`sharpe_annual` (1.53 -> 1.67) but *lowered* the scored `dsr` (0.4440 ->
0.3702) and `sharpe_annual` (1.827 -> 1.719) on the actual validation
data, despite a broad dev plateau across both parameters -- the same
pattern round 6 hit with the macro-EMA gate. A broad dev plateau is
necessary but not sufficient evidence a swing-width change is a general
detector-mechanics improvement rather than a fit to the specific shape
of development-era pullbacks; "better on dev" is being treated as
uninformative by itself from here on, per instructions.

## Round 3

Hypothesis: round 2's asymmetric swing confirmation improved dev Sharpe
but regressed the scored `dsr` (0.4440 -> 0.3702) -- a dev-vs-validation
split exactly like round 6's macro-EMA regression. First reverted
`STRUCTURE_SWING_LEFT`/`STRUCTURE_SWING_RIGHT` back to symmetric
`STRUCTURE_SWING = 5` (round 1's scored configuration). On review, a
revert alone repeats round 1's score exactly, which the plateau rule
treats as no improvement over the best score so far (round 1), so this
round also needed one substantive, mechanism-first change layered on
top -- specifically one with a predictable sign of effect that doesn't
rely on a dev-Sharpe comparison to justify, per the instruction that
"better on dev" is close to uninformative for this agent.

The mechanism tried first: trading costs are `|position change| x
10bps/side`, so for the same trigger frequency, a smaller trade is
strictly cheaper (Davis-Norman-style fixed-transaction-cost theory: once
a no-trade band is breached, trade back to its near edge, not all the
way to the noisy target estimate). Implemented this in
`_apply_rebalance_band` (land `REBALANCE_BAND` short of the new target
on a same-sign rebalance, full jump preserved on direction flips). This
is wrong for this architecture and was reverted before keeping it: that
theory assumes the band is small relative to typical position size, but
here `REBALANCE_BAND = 0.2` is comparable to or larger than typical
target magnitudes (mean |position| ~0.02-0.03, per round 2's probe), so
landing band-short of a *discrete* re-rating (the OTE ramp's 0.2->1.0
graduation, or a regime-damp release) leaves a large, persistent
tracking gap rather than a one-bar rounding error -- confirmed on
`dev/check_strategy.py`: dev `sharpe_annual` fell 1.53 -> 1.31 and,
more importantly, `no_ote`'s ablation (1.3246) scored *above* the full
strategy (1.3125), breaking the required ablation invariant outright.
That's a structural argument against the idea for this specific
pipeline, not a dev-Sharpe comparison, so it was discarded rather than
tuned.

Change (kept): `tools/strategy.py` adds `STRUCTURE_ATR_N = 16` (vs. the
detector's 14-bar default) to `STRUCTURE_PARAMS`, lengthening the
Wilder ATR window that `vol = atr/close` is built from. Mechanism:
Wilder's smoother's effective sample size scales with `atr_n`, so a
longer window has proportionally lower sampling variance (a property of
averaging, true for any period); a noisier ATR crosses the 0.2
rebalance band on a one-bar blip that reverts next bar more often than
a steadier one does, paying for a round-trip trade that nets no signal.
Predicted sign: fewer noise-driven round-trips, lower turnover, lower
cost drag, higher per-period Sharpe -- independent of development- or
validation-period price shape. The increase is kept small (16, not a
larger value like 21) because 21 was checked purely as a safety probe
(not for its Sharpe) and also tripped the `no_ote` ablation invariant on
dev, the same structural warning sign as the rejected band-edge idea;
16 does not.

Checked on `dev/check_strategy.py` (safety checks only, not used to pick
the best-scoring value): `assert_causal` passes; `trades` is unchanged
at 274 (atr_n barely moved it, leaving the same margin above the 100
floor); all five `ablations()` entries still score strictly below the
full strategy (`no_ict=1.00, no_vol_target=0.33, no_ote=1.31,
no_regime=1.08, no_band=0.73` vs. `1.53`). `ruff check` and
`ruff format --check` are clean on `agents/ict-bot-tuned`.

Risk: the dev-Sharpe effect of lengthening `atr_n` is itself close to
flat/uninformative by design (not used to select the value), so the
honest claim is only the mechanism (less noise in the vol estimate ->
fewer wasted round-trip trades), not a measured improvement; it's a
modest, conservative change precisely because the one data point
available (the `no_ote` ablation tripping at 21) suggests this
pipeline's OTE/vol-target interaction is more sensitive to `atr_n` than
expected, and a larger, more "obviously textbook" window (21) was
avoided for that reason. If the validation period's volatility is
dominated by genuine regime shifts faster than ~16 bars, this change
could slow the response and cost more than it saves; the opposite
("validation volatility is noisier at the single-bar level than
development's") is the case the mechanism predicts this helps.

## ict-bot-v2 round 1

Hypothesis: dsr 0.427 is short because Sharpe (1.83) is limited, not trade
count. Probed on dev with `dev/probe_params.py`: TARGET_VOL 0.001/0.0025/0.006
and REBALANCE_BAND 0.05 all lowered dev Sharpe (1.32/1.08/0.97/0.97 vs 1.53),
so low turnover is what helps (positions are ~0.15, below the 0.2 band, so
trades are essentially trend flips). Not changed.
Change: VOL_REGIME_DAMP 0.3 -> 0.1 (deeper risk-off in the top-30% vol
regime). Dev Sharpe 1.53 -> 1.55, trades 274 unchanged, drawdown 0.011, all
five ablations still worse than full (no_regime 1.43). Small, expected-sign.
Risk: effect is marginal; dsr may stay below 0.5. Next: look for a better
direction signal, not more sizing tweaks.

## ict-bot-v2 round 2

Hypothesis: a multi-scale vote on market-structure trend (swings 5 plus 3 and 8)
would reduce whipsaw flips. Dev: Sharpe 1.47 vs 1.55, trades 300 vs 274, so
worse. Reverted (code removed, behaviour identical to round 1).
All ablations still worse than full with it on. Risk: no score change expected;
dead-ish code path kept small. Next: try a different signal (e.g. premium/discount
filter), not swing scale.

## ict-bot-v2 round 3

Hypothesis: a premium/discount filter (damp size when long in premium or short
in discount, using `range_position`) would improve entry quality. Probed with
`dev/probe_pd.py` (threshold 0.5/0.8/0.95 x damp 1.0/0.5/0.2): every damp<1
lowered dev Sharpe (1.55 -> 1.13-1.23 at damp 0.5, 0.35-0.75 at 0.2) and raised
trades from 274 to ~1500, since the multiplier toggles around the rebalance
band. Consistent with the earlier-round finding that BTC trends live in
premium/discount extremes. Rejected; strategy.py unchanged (identical to round 1,
ablations unchanged). Only addition: dev/probe_pd.py. Expect no score change.
Next: untried ICT ideas are session/kill-zone timing (weak on 4h bars) and
breaker/mitigation exits; sizing and structure-width are exhausted.

## ict-bot-v3 round 1

Hypothesis: diversification. Components (trend, regime, liquidity) have dev return correlations 0.62/0.09/0.03.
Change: strategy.positions() is an inverse-volatility blend (expanding std of each component own lagged-position return stream, weights sum to 1, equal until 250 bars). Components untouched; old single strategy kept as trend_positions. ablations() drop each component with renormalised weights.
Dev: ensemble Sharpe 1.68 (components 1.55/1.30/1.28), dd 0.023, fold_win 1.0, causal ok; all 3 ablations worse (1.45/1.58/1.59). Trades ~11500 (weights drift each bar, tiny cost). Risk: dev gains were not predictive in past rounds; liquidity has a lower exposure so its weight is smaller.

## ict-bot-v3 round 2

Hypothesis: ensemble Sharpe 1.56 on validation is below the parent's 1.83 because per-bar drifting inverse-vol weights trade nearly every bar (4385 trades), paying cost with no signal.
Change: weights refreshed every WEIGHT_REFRESH=180 bars (causal, held between), components untouched.
Dev: Sharpe 1.62 (was 1.68 with per-bar weights; cost is the point, not dev Sharpe), trades 890 (was ~11500), dd 0.023, fold_win 1.0, causal ok, all 3 ablations worse (1.38/1.50/1.60).
Risk: dsr may still fall short; no new edge, only less cost drag.

## ict-bot-v3 round 3

Hypothesis: dsr is limited by validation Sharpe (1.56, vs parent 1.83), not cost. Probed (scratch scripts, deleted) whether the blend weighting or warm-up is the cause: (a) RISK_MIN_PERIODS 30/60/120/250 on four 4385-bar dev slices: no consistent effect (+-0.1 Sharpe either way); (b) inverse-risk exponent 0/1/2/3 on five dev slices: exponent 1 (current) is best or near-best on 4 of 5 slices, exponent 2-3 clearly worse, 0 (raw positions) mixed; (c) equal-gross-exposure weights: dev 1.96 with full-sample constants but 1.66 with causal expanding estimates, so the gain is look-ahead, not real.
Change: none to tools/. Weights are already near what these probes support; any further tweak would be dev-fitting, which earlier rounds showed does not transfer to validation. No trial spent on a no-op change.
Risk: dsr stays ~0.27; closing the gap needs a new edge in a component (barred by the goal) rather than blend mechanics.
