# Plan: funded (prop-firm) crypto accounts

The owner's money plan (which firm, which size, when to step up) is kept separate in `docs/MONEY-PLAN.md`; this document and the research under it produce the configurations that plan executes.

Written 2026-10-18 after the owner set the end goal: make money through crypto prop-firm funded accounts, aiming at a $100k account, across several firms. This plan sits on top of `docs/PLAN.md` and keeps its rules: pre-register before running, count every trial, never read the 2025+ holdout for tuning, no real orders or keys without the owner's explicit approval, position limits and a kill switch.

**Design principle (owner's instruction):** firm rule sets are used as a *test harness*, a family of constraints to evaluate against, not as numbers to design toward. Strategies are designed for the general properties every evaluation rewards (steady equity, bounded daily loss, bounded drawdown from a floor, a target reached in reasonable time, survival once funded) and are then scored across the whole family. A strategy that only passes one firm's exact numbers is a failure of this plan.

## 1. What an evaluation rewards (the general shape)

Across the firms surveyed (see section 6) the rules share one shape: reach a profit target `T` (typically 8–12% in one or two phases) before equity breaks a floor `D` below the start (6–12%; static, or trailing at end of day or tick by tick), never lose more than `L` in one day (2–6%, on live equity including open positions), log a minimum number of "qualifying" profitable days (often around 0.8% of the initial balance), sometimes inside a time limit (none at some firms, 30–60 days at others), sometimes with a consistency cap on the share of profit from one day, and then survive as a funded account under the same floor with an 80–90% split.

For a strategy with daily return drift `μ` and volatility `σ` this is a gambler's-ruin problem: the chance of reaching `+T` before `−D` rises with the Sharpe ratio and falls with position size, while the expected time to the target falls with size. Without a time limit, smaller is safer; with one, there is an interior optimum; qualifying-day thresholds put a lower bound on size. The daily cap is the binding constraint for crypto because of gap days, and it is measured intraday, so daily-close simulations *understate* breaches.

## 2. Where the current strategies stand (daily-close simulation, 2019-06 to 2026-10, 10 bps per side)

Preliminary sketch, made before the simulator (which uses starts every 14 days and the full rule family; see 6a). Weekly start dates, static floor, two-step rules of 10%/5% targets, 5% daily cap, 10% floor, five qualifying days at 0.8%:

| strategy | size | P(pass two-step) | median days | P(funded survives 1 year) | avg monthly |
|---|---|---|---|---|---|
| shadow `btc+eth-ensemble` | 1.0x | 0.55 | 73 | 0.00 | 2.1% |
| shadow `btc+eth-ensemble` | 0.5x | 0.80 | 222 | 0.96 | 1.25% |
| crypto trio (incumbent, shadow, dollar-weak) | 1.0x | 0.60 | 92 | 0.10 | 2.5% |
| crypto trio | 0.5x | 0.88 | 244 | 0.97 | 1.3% |
| four-account ensemble (with ETF sleeves) | 1.0x | 0.74 | 111 | 0.58 | 2.1% |
| four-account ensemble | 0.5x | 0.99 | 336 | 1.00 | 1.1% |
| BTC buy and hold | 1.0x | 0.25 | 32 | 0.00 | — |

Reading: at full size the trend strategies get funded about half the time and then lose the account within a year; at half size they pass four times in five, take about seven months, and keep the account, earning roughly 1–1.3% a month (about $1,000 a month at an 80% split on $100k). The ETF sleeves are what make the four-account mix safest, and they are mostly not tradeable at crypto prop firms. In 2025-26 alone the shadow at 0.5x passed 16 of 17 decided starts. Caveats: daily closes, the lab's cost assumption, selection of these strategies on the same history, and no modelling of a firm's own spreads, funding or slippage.

## 3. Strategy review: keep, drop, change

* **Keep:** `btc+eth-ensemble` (passed its holdout), `dollar-weak` (passed its holdout), the incumbent as a benchmark. They are the only rules with out-of-sample support.
* **Drop for this goal:** ICT, perpetual-market and on-chain signals, moments, time-series, batches 1 and 3, the four-coin basket, XRP, GBTC premium (all failed their pre-registered bars or holdouts). The seven trained non-trading agents (plus the toy and a clone) are tooling, not strategies.
* **Change:** sizing. The strategies were built for a 40% volatility target, which is far too large for any evaluation. The missing piece is not a new signal but a **sizing and risk layer** that maps a signal to a position under floor, daily-cap and target constraints, plus an **intraday guard**.
* **Not tradeable at most crypto firms:** the ETF sleeves (`defensive-trend`, `faber-4`, `managed-futures`). At multi-asset firms, gold and index CFDs can proxy two of them; test that only if a firm is confirmed to offer them.

## 4. New agents (each pre-registered and counted; 52 trials counted through the ETF forward test, plus one reserved for the pre-registered but unrun no-trade band, so later counts start from 53)

1. **`floor-sizer`** (execution layer, no new signal): position = signal × min(1, distance to the floor ÷ initial distance), capped so that a 3σ one-day move stays inside the daily cap (σ from the strategy's 20-day realised volatility). This is CPPI-style sizing for a static floor; for trailing floors the distance uses the trailing floor. No free parameter (as pre-registered in `docs/research/preregistration-prop-layers.md`). Scored across the rule family.
2. **`daily-guard`** (intraday risk layer): using Coinbase hourly bars, flatten the position when the intraday loss reaches a fixed fraction of the daily cap, and stay flat until the next daily reset. Scored by breach rate and return give-up on hourly data, across the family of caps.
3. **`short-trend`** (signal, one trial): the averaged-SMA trend rule allowed to go short on perpetuals when the trend is down, with historical funding from the Binance archive charged. Evaluations reward absolute return in both directions; the long/flat research never tested the short side. Pre-2025 study, then one-shot holdout, same bars as before.
4. **`target-stop`** (behavioural rule): once a phase's target is reached, stop trading that phase; once funded, bank at each payout. Tested as part of the simulator (it changes the pass path, not the signal).
5. **`firm-allocator`** (portfolio over firms): given the family of rule sets, fees, splits and a strategy's simulated pass and survival rates, choose which strategy and size to run at which firm, with staggered starts and no more than a fixed share of total fees at risk at once. Firm risk (payout denial, shutdown) is diversified across firms; strategy risk is not, and the allocator reports both.
6. **`challenge-simulator`** (harness, not a trial): `lab research prop` runs any strategy's daily and hourly returns through the whole rule family and reports pass rate, time to pass, funded survival, expected payout per fee, at 10/30/60 bps costs. `lab paper challenge` (not yet built; part of P5) will apply the same family to the four live paper accounts' equity logs so the paper accounts double as mock evaluations without any extra trading.

The no-trade band, pre-registered on the unmerged `no-trade-band` branch (`docs/research/preregistration-no-trade-band.md` there) and not yet run, stays: it cuts the number of fills, which matters under a firm's spreads.

## 5. Rule family for testing (ranges, not a firm)

As implemented and pre-registered (`docs/research/preregistration-prop-simulator.md`): target 10% in one phase or 10% then 5% in two; daily cap 3% or 5% (tested on the worst hourly point where hourly bars exist); floor 6% or 10%, static or end-of-day trailing; qualifying days none or 5 at 0.8% of the initial balance; time limit none, 30 or 60 days; consistency cap none or 40% of profit from the best day. 192 cells. A strategy is reported by its *weak-quartile* result across the family, not its best cell. (An earlier draft of this section listed wider ranges; the implemented family is the one above.)

## 6. Firms surveyed (as rule sets to test; nothing here is an endorsement)

Named most often in 2026 comparisons: HyroTrader, Breakout, Crypto Fund Trader, FundedNext, Velotrade, SizeProp, BrightFunded. Points that matter for an automated strategy: drawdown model (static at Velotrade and SizeProp; static-then-trailing at Crypto Fund Trader; EOD trailing elsewhere), consistency rules (none at several; a 40%-of-target-per-day cap at HyroTrader), time limits (none at several), and **bot policy, which is inconsistent across sources**: SizeProp allows browser-driven bots but blocks direct API trading; HyroTrader's terms restrict automation unless expressly permitted; DXtrade's API support is disputed. Written confirmation from each firm is required before any automation is planned.

**Due diligence the owner keeps:** the business model is fee-funded, and payout denials and shutdowns are documented across the industry (The Funded Trader paused in 2024). One unverified "firms to avoid" list flags Velotrade's crypto division for unpaid approved payouts since late 2025; this is unconfirmed but is a reason to verify on-chain payout records and recent complaint clusters before paying any fee. The lab never pays a fee, opens an account or holds a key on the owner's behalf.

## 6a. P1 result (2026-10-18, `docs/research/results/prop-simulator.md`)

Scored by the weak quartile of the 192-cell family at 30 bps per side, every current strategy passes only 9–15% of the time and no funded account survives a year in the weak quartile. The breakdown shows why: a 30-day time limit cuts the crypto trio's mean pass rate from 68% to 6% (60 days: 14%), and a trailing floor cuts funded survival from 59% to 11%; daily caps, qualifying days and consistency caps matter far less. In the lenient shape (two phases, 5% cap, 10% static floor, no clock) the trio at half size passes 91% of starts in a median 222 days and survives a year 93% of the time. So the strategies suit firms with **no time limit and a static floor**, and are unsuited to firms with short clocks or trailing floors; a faster path to the target is the design gap P2 must address, within the drawdown bound.

**Owner's decision after P1 (2026-10-18):** target firms with **no time limit and a static floor**. The whole family is still reported; decisions from P2 on are made on that sub-family (32 of 192 cells). A faster-signal search is not started.

## 6b. P2 result (2026-10-18, `docs/research/results/prop-layers-study.md`)

Under the pre-registered rule the two layers **together** are adopted for every strategy (the guard alone is adopted for every strategy too; the sizer alone only for the incumbent, the trio, the four-account mix and BTC, not for the shadow candidate or `dollar-weak`). On the decision sub-family at 30 bps the crypto trio at 0.75x goes from a weak-quartile pass rate of 45% and funded survival of 0% (baseline) to 62% / 63% with the guard alone, 66% / 17% with the sizer alone, and **99.8% / 99.7% with both**, at a median 89 days to pass; the shadow candidate with both reaches 84% / 86%, `dollar-weak` 85% / 76%. The whole-family figures barely move, because time limits still bind. Why the combination is so strong in this simulation: the guard means the daily cap is never crossed at the close, and the floor-aware sizer shrinks the position toward zero as equity nears a static floor, so the floor is approached but not crossed; without a clock the strategies then reach the target eventually. Caveats that matter before believing the numbers: a gap through the guard's trigger is not modelled (hourly closes), the flatten fill is assumed at the trigger plus 10 bps, the sizer's cap uses the strategy's own 20-day volatility, and the sub-family is the friendly quarter of the rule space by construction. Next: P3 (short side) and the paper-account mock evaluations, then the pilot plan.

## 6c. P3 result (2026-10-18, `docs/research/results/short-trend-study.md`)

The short-side rule **does not earn a place**: on 2020-2024 with funding charged, `short-trend` has Sharpe 0.79 against the funded long/flat candidate's 1.20, a Deflated Sharpe of 0.29 at 56 trials, an 8% bootstrap chance of beating the candidate, a slightly larger drawdown (34% against 33%), and on the decision sub-family with both P2 layers a weak-quartile pass rate of 58% against 89% (survival 86% against 91%). All four pre-registered conditions fail, so there is no holdout step; the long/flat candidate stays the base strategy and the 2025+ data is unread for the short rule. The yearly table shows the short side far behind in the 2020-21 bull years (Sharpe 1.54 and 0.34 against 2.25 and 0.91), the only positive strategy in 2022 (0.58 against -1.96), and behind again in 2023-24; one good bear year does not pay for the rest. Funding over the window cost the long/flat candidate 43% of capital and the short rule 38%, so funding is a real drag on any perpetual strategy and belongs in the pilot plan's cost estimate.

**Owner's limits (2026-10-19):** never more than a **$100,000** account at any one firm; the pilot starts with **$25k-$50k** evaluations, **one paid attempt at a time** (a second firm only after the first is funded or has failed); perpetual funding is priced into every estimate; firms with no time limit and a static floor only. The allocator enforces the cap in code.
## 6d. No-trade band result (2026-10-19, `docs/research/results/no-trade-band-study.md`, trial 57)

**Not supported.** A 10% band on the shadow candidate leaves the Sharpe unchanged (1.321 against 1.322 at 10 bps; 1.153 against 1.130 at 60 bps) but cuts turnover only from 10.8 to 9.7 times capital a year, far short of the pre-registered halving: the daily volatility-target adjustments are mostly larger than 10% of the position, so the band rarely binds. Positions keep being adjusted daily; the holdout command (`band-holdout`) is never to be run. The lesson for the pilot: turnover of about 10x capital a year per side is intrinsic to volatility targeting, so the cost assumption (30 bps per side) must be checked on the firm's demo, not assumed away.

## 6e. Corrected results (2026-10-19, after the adversarial review; `docs/research/results/prop-layers-study.md`, `p6-sizing.md`, `prop-allocator.md`)

With the corrected simulator (hourly lows and closes for every strategy, cap and floor on the lows against the phase start, the guard as an hourly check, funding charged, pass counted within a year over all starts, monthly payouts in the funded year), on the decision sub-family at 30 bps: the crypto trio at 0.75x with both P2 layers passes **21%** of starts within a year, **32%** are stuck, and a funded account survives a year **15%** of the time (the ideal-stop bound: 17% / 35% / 16%); the shadow candidate alone: 12% / 29% / 2%. The layers are still adopted by the P2 rule (survival rises from 0% to 15%), but the levels are far below what the first run showed (99.8% / 99.7%), which was an artifact. P6: **no item adopted**; cap-aware sizing at basket level gives 17% / 8%, per coin 12% / 0%, the shadow alone 10% / 0%, weekly decisions 14% / 0% with the lowest stuck share (9%) and the highest funded income. The allocator's value per attempt is **about break-even at the eligible firms** (Velotrade +$47 at $50k, HyroTrader -$20 at $50k; the first published figures of about -$370 and -$660 double-counted funding, which the paths already charge, and were corrected on 2026-10-20), because the funded income these strategies earn at a safe size (about 5-6% of the balance a year net of funding) times a 24% pass chance and a 75-80% survival chance barely covers the fee. P8 (pressing the size back to 1.0 while ahead, trials 73 and 74) lowered the pass rate (21% to 12-15%), so it was not adopted. One-lever sensitivities on the allocator (optimistic, not decision rows): valuing a no-clock firm by its decided outcome gives about +$300 to +$560 per attempt at $50k, a fee refund adds about $70 to $90, and valuing up to four funded years gives about +$1.5k to +$1.9k; a firm that charges no funding would add roughly four to nine points of income a year but none states that in writing. Conclusion: with the current strategies the prop-firm route is roughly zero expected value on the realistic bound, with the sign decided by assumptions the lab cannot yet check (fee refunds, payout reliability, funded life beyond one year); the pilot stays paused and the money plan stays at rung 0.

## 7. Milestones

* **P1 — Simulator and rule family** ✅ (`lab research prop`), pre-registered scoring; current strategies scored. No trials. The `lab paper challenge` view moved to P5.
* **P2 — Sizing and guard** ✅ (`floor-sizer`, `daily-guard`, `lab research prop-layers`), pre-registered and run on the same full history as P1 (the strategies' holdouts are already spent, so there is no separate holdout step); both layers together adopted.
* **P3 — Short side** ✅ run (`short-trend`, `lab research short-trend`): did not earn a place; no holdout.
* **P4 — Allocator and firm matrix**, with the owner's confirmed firm list and bot policies; a written pilot plan (fees at risk, limits, kill switch, payout handling, taxes).
* **P5 — Mock evaluations** (`lab paper challenge`, built 2026-10-19, in the Monday snapshot) on the paper accounts for at least four weeks under the decision sub-family, then the owner decides on a first paid evaluation.

## 7a. P6 — improving the bots and the ensemble to meet the requirements (proposed 2026-10-19)

The owner's instruction: keep it simple but effective. The airtight review (`docs/research/assumptions-register.md`) shows where the requirement actually bites: not in the signal but in **one-day loss against a daily cap measured intraday**, and in the time to reach the target at a size that is safe against that cap. Proposed program, each item pre-registered and counted, scored on the decision sub-family with **both guard-fill bounds** reported:

1. **Cap-aware sizing (replace the volatility target):** size the position so that the worst plausible one-day loss stays inside the cap without relying on the guard: `size = min(1, k × cap ÷ worst-day loss)`, with the worst-day loss taken from the trailing 250 days of hourly worst points (known at the start of the day) and `k` fixed in advance at 0.8. One parameter, no fitting; the guard stays as a backstop. Expected effect: survival close to the optimistic bound without the gap tail; the cost is time to the target.
2. **Per-coin caps, not per-portfolio:** apply the same sizing to each coin separately, so an ETH gap cannot breach the cap on its own.
3. **Signal simplification:** test whether the trio is better than its best single member under the family (the three rules are correlated 0.6-0.9; the trio's benefit may be small once sized to the cap). If the shadow candidate alone with cap-aware sizing is not worse on the weak quartile, use it; fewer moving parts.
4. **A slower, cheaper variant:** decide weekly instead of daily (positions held through the week), which cuts turnover from about 10x to roughly 2x capital a year; test whether the weak-quartile pass rate survives the slower response. Turnover is the main cost at a firm.
5. **Nothing else new until these are done.** No new signals, no new assets; every addition lowers the Deflated Sharpe of what exists.

Decision for each item: adopted only if the pessimistic-bound weak-quartile survival rises and the pessimistic-bound pass rate does not fall by more than 0.05, at 30 bps per side, with funding charged.

## 8. What this cannot promise

The pass rates above come from the same history the strategies were selected on, so they are optimistic; daily-close simulation hides intraday breaches; a firm's execution, spreads and funding are not modelled until measured on its demo; and no amount of simulation removes firm risk. A funded account at half size earning about 1% a month is the realistic shape of success, not 10% a month.
