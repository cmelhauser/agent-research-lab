# Assumptions register for the prop-firm track

Started 2026-10-19 at the owner's request ("make everything airtight; real money in the end"). Every assumption the prop-track numbers rest on, with its status: **verified** (checked against data or a source), **modelled** (a choice inside the simulation, with its sensitivity measured), **unverified** (not yet checked), or **weak** (checked and found optimistic). This file is updated as checks are done; the adversarial review's findings are appended in section 9.

## 1. Data

| assumption | status | evidence / note |
|---|---|---|
| Daily bars are point in time; features use only data available before each decision | verified | `pit.asof_join`, `tests/test_features_causality.py`, `split.training` cuts on `available_at` |
| Hourly bars exist for BTC (Coinbase) and ETH (Binance spot) and cover the simulated history | verified | BTC hourly 2015-07 to 2026-10-12; ETH hourly 2017-08 to 2026-09-30; days after the archive end fall back to daily closes |
| Funding rates (Binance USD-M, 8-hourly) are complete for 2020-2026 | verified | 7,395 rows each for BTC and ETH, no gaps found |
| The ETF daily bars are total-return (dividends included) | verified | Yahoo `adjclose`; `range=max` bug fixed (explicit period) |

## 2. Strategies

| assumption | status | evidence / note |
|---|---|---|
| The crypto trio's rules have out-of-sample support | partly verified | `btc+eth-ensemble` and `dollar-weak` passed one-shot 2025+ holdouts; the incumbent is the pre-selected benchmark rule; the *combination* (equal thirds) was never held out |
| Every search was counted (57 trials) and bars used the Deflated Sharpe | verified | trial counts in each pre-registration; `holdout-records.jsonl` |
| Strategy returns are net of fees and slippage | verified | engine charges `costs.per_side` on every change; 30 bps used at the decision level |
| Rebalancing between the three accounts of the trio costs nothing | weak | the trio is an average of three return streams; a real single account would hold the average position and pay the fills of the average, which is not identical; not yet measured |
| Turnover is about 10x capital a year per side and cannot be cut by a band | verified | no-trade band study (trial 57) |

## 3. The challenge simulator

| assumption | status | evidence / note |
|---|---|---|
| Phase logic (target before cap/floor/clock; two phases chained; floor and qualifying count reset per phase) | verified by tests | `tests/test_prop.py` hand-made paths |
| Daily cap measured against the phase's starting balance, on the worst intraday point where hourly data exist | **weak** | the single strategies use hourly worst; **the trio and the four-account mix were scored on daily closes only** (hourly worst was not wired to composite strategies); corrected in scratch: with the legs' hourly worst the trio's raw 3% cap breaches rise from 0.96% to 1.52% of days; code correction pending |
| The trailing floor follows end-of-day equity without a breakeven stop (the stricter reading) | modelled | some firms stop trailing at breakeven; the owner's decision sub-family is static-floor only, so this matters little for decisions |
| Starts every 14 days are independent samples | weak | overlapping windows; weekly starts give the same weak-quartile figures (0.998 / 0.993), so the ranking is stable but the confidence is overstated |
| Weak-quartile scoring across the family is what the pre-registration says | verified | `summarise()` takes the 25th percentile over cells |

## 4. The two layers (P2)

| assumption | status | evidence / note |
|---|---|---|
| The sizer uses only information known at the start of the day | verified | `realised_sigma` shifted by one day; distance to the floor from the previous close |
| The guard's flatten fills at the trigger (60% of the cap) plus 10 bps | **weak** | hourly data: when the trigger is hit (about 1% of days at a 5% cap, 3.3% at 3%), the day's worst hourly point overshoots it by a median 0.4 points and up to 3.7 points; 23-34% of hits overshoot by more than one point |
| Survival and pass rates with both layers (trio 0.75x): 99.8% / 99.7% | **superseded** | that figure assumes the trigger fill. With the fill at the day's worst hourly point (the pessimistic bound) the same setup gives 45% / 10%; at 0.5x 70% / 15%; at 0.35x 88% / 73% with a median 248 days to pass. The truth lies between the bounds and depends on how fast the guard acts and on gaps; both bounds are to be reported from now on |
| A single day cannot lose more than the cap | **false at 0.75x** | the trio's worst hourly day is -9.5% at 1x (-7.1% at 0.75x), beyond any cap; only intraday flattening or a smaller size prevents a breach on such a day |

## 5. Costs and funding

| assumption | status | evidence / note |
|---|---|---|
| 30 bps per side is realistic at a firm | unverified | must be measured on the firm's demo (spreads, commissions, slippage) |
| Perpetual funding costs about 8.6% of capital a year on the long side | modelled | Binance USD-M rates 2020-24 charged to the long/flat candidate (43% over five years); a firm's funding and swap terms differ (Velotrade 0.05% a night, SizeProp 0.0167% per 8h per the matrix) |
| Unknown funding is charged, not ignored | verified | allocator change 2026-10-19 |

## 6. The allocator and the pilot numbers

| assumption | status | evidence / note |
|---|---|---|
| "P(pass) = 1" at every eligible firm | **artifact** | it means no simulated path broke a rule under the trigger-fill assumption; see section 4; to be recomputed with both fills |
| Value per attempt | rough | pass chance x funded months x net monthly x split x size minus fee; ignores execution, payout caps (HyroTrader 5% of balance, Velotrade 20x fee on the first two payouts), consistency rules, and firm risk |
| The nearest family cell represents the firm | modelled | several firms have 3-5% floors on some plans, narrower than the family's 6%/10% cells; the allocator maps to 6%, which flatters them |
| Firm facts | mostly verified on the firms' own sites | bot/API policy unknown or restricted at Breakout, SizeProp, Crypto Fund Trader; fees per size from third parties at four firms; payout reliability has no independent verification anywhere |

## 7. The paper accounts

| assumption | status | evidence / note |
|---|---|---|
| Paper equity tracks the backtest within two points | verified so far | 3-4 days of data; the Monday snapshot checks it |
| The ETF account's return-based simulation equals trading | modelled | no slippage on missed bars; commission-free assumed; not a real broker |
| `lab paper challenge` reads consecutive trading days | modelled | logged decision days only; a missed hourly run leaves a gap that the view does not see |

## 8. What a real account has that the simulation does not

Leverage and margin calls; liquidation before the firm's floor; weekend and holiday gaps; platform outages and API limits; spread widening in stress; funding settled at intervals rather than daily; payout caps and consistency rules; KYC and account rules that change; the firm's own risk desk closing positions; the owner's execution latency when orders are manual.

## 9. Findings of the adversarial review

To be appended from the red-team review.
