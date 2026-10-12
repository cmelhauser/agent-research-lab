# ICT concepts as code

The exact rules behind `lab/features/ict.py` (milestone M4). ICT ("Inner Circle Trader") concepts are taught informally and applied by eye. These are one explicit, testable reading of each, with parameters a builder can tune (`IctParams`). They are hypotheses to test, not established edges: there is little published evidence for ICT, and "no edge" is a valid result (see `docs/PLAN.md` §4).

## The causal contract

Every detector returns one row per input bar, and row *i* uses only bars 0..*i*.

- **Patterns that need later bars to confirm** (swing points need `right` bars after the pivot) appear on the **confirming** bar, never on the pivot bar.
- **State** ("the active gap", "the active order block") is what was known at each bar's close.
- **Proof:** `tests/test_features_causality.py` recomputes every detector on data cut off at many points and requires identical rows. It also requires that rewriting the future leaves the past untouched.

Bearish patterns are bullish patterns on the mirrored chart (prices negated, highs and lows swapped), so each concept has one implementation.

## Definitions

| Concept | Rule | Parameters |
|---|---|---|
| **ATR** | Wilder's average true range. True range = max(high − low, \|high − previous close\|, \|low − previous close\|). | `atr_n` (14) |
| **Swing high / low** | Swing high at pivot *p*: high[*p*] is above the `left` bars before it and at least every high in the `right` bars after it. Reported at bar *p* + `right`. | `swing_left` (2), `swing_right` (2) |
| **Displacement** | Candle body ≥ `displacement_atr` × the ATR **as of the previous bar**, so a big candle doesn't raise its own threshold. | `displacement_atr` (1.5) |
| **Fair value gap (FVG)** | Bullish at bar *i*: low[*i*] > high[*i*−2], gap (high[*i*−2], low[*i*]). Bearish: high[*i*] < low[*i*−2]. Gaps smaller than `fvg_min_atr` × ATR are ignored. A bullish gap stays active until a later low reaches its bottom; the newest active gap is reported. | `fvg_min_atr` (0) |
| **Break of structure (BOS)** | A close beyond the last confirmed, unbroken swing high or low, as known before this bar. Each level can be broken once. | — |
| **Market structure shift (MSS)** | A BOS against the prevailing trend. Trend is +1 after a bullish BOS, −1 after a bearish one. | — |
| **Liquidity (BSL/SSL)** | Buy-side liquidity rests above confirmed swing highs not yet traded through; sell-side below swing lows. | — |
| **Liquidity sweep** | The bar trades through a resting level but closes back inside it. Any trade through removes the level, swept or broken. `*_equal` counts levels within `equal_tolerance_atr` × ATR of the swept one; 2+ means equal highs/lows. | `equal_tolerance_atr` (0.1) |
| **Order block (OB)** | On a bullish BOS with a bullish displacement in the preceding `ob_lookback` bars: the last down-close candle in the `ob_lookback` bars before that displacement. Zone = its low..high. It stays active until a close below the zone. | `ob_lookback` (10) |
| **Optimal trade entry (OTE)** | After a bullish BOS: leg from the last confirmed swing low to the highest high since, updated bar by bar. Zone = leg high − 0.79 × range to leg high − 0.62 × range; "sweet spot" 0.705. It ends on an opposite BOS or a trade below the leg low. | — |
| **Premium / discount** | Close position in the range between the last swing high and low: 0 = low, 1 = high; above 0.5 is premium. | — |
| **Killzones** | Bar open time in New York, DST-aware: Asia 20:00–24:00, London 02:00–05:00, NY AM 07:00–10:00, NY PM 13:30–16:00. Crypto trades 24/7, so whether these matter is itself a hypothesis. | — |
| **Previous day high / low** | High and low of the previous New York calendar day, usable from the next day on. | — |

## On 11 years of Coinbase BTC-USD hourly bars (2015-07 to 2026-10)

98,374 bars, with all detectors computed in about 7 seconds:

| Signal | Count | Per day |
|---|---|---|
| Bullish / bearish BOS | 4,917 / 4,304 | 1.2 / 1.05 |
| Bullish / bearish MSS | 2,295 / 2,295 | 0.56 each (shifts alternate) |
| Buy-side / sell-side sweeps | 4,868 / 5,223 | 1.2 / 1.3 |
| Sweeps of equal highs / lows | 349 / 351 | ~0.09 |
| Bullish / bearish FVGs | 10,209 / 8,741 | 2.5 / 2.1 |
| Bullish / bearish displacement | 2,244 / 2,336 | 0.55 / 0.57 |

These are raw counts at default parameters. Whether any combination predicts returns is the job of M5 (timeframe scan and information coefficients) and M6 (backtest with overfitting controls).
