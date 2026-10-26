# Pilot plan: a first paid prop-firm evaluation

> **Superseded by `docs/PLAN-pilot-own-capital.md` (the own-capital pilot) and `docs/PLAN-swarm-profit.md`. Kept for the record.**

**PAUSED 2026-10-19 by the owner** until the corrections in `docs/research/assumptions-register.md` (section 9, items 1-11 and 14-15) are made and re-run. No fee, no firm contact, no demo account until the owner lifts the pause. The owner's money plan is `docs/MONEY-PLAN.md`; this document is the technical procedure it will call on.

Written 2026-10-19 (milestone P4 of `docs/PLAN-prop.md`). This is a plan for the owner to act on; nothing in it is automated, no fee is paid by the lab, no key is held by the lab, and no code that places orders exists or will be written until the owner approves this plan in writing, with the position limits and the kill switch below.

## 1. Limits set by the owner

* **Never more than $100,000 of account size at any one firm.** The allocator refuses larger sizes in code (`MAX_PER_FIRM`).
* **Pilot sizes $25k or $50k**, chosen by the allocator's value per attempt; the $100k size only after a pilot account has been funded and paid out at least once.
* **One paid attempt at a time.** A second firm is considered only after the first attempt is funded or has failed. Fees at risk at any moment: one evaluation fee (roughly $200-$550 at the pilot sizes, per the firm table).
* **Firms with no time limit and a static floor only**, verified in writing with the firm before any fee is paid (rule set, automation policy, funding, payout terms).

## 2. The strategy and its sizing

* **Base strategy:** the crypto trio (the incumbent `sma100+voltarget`, the shadow `btc+eth-ensemble` and `dollar-weak`, equal thirds), which is the only set with out-of-sample support (two of its three rules passed one-shot holdouts; the third is the benchmark rule). The short side was tested and rejected (P3).
* **Size:** 0.75x of the rules' own volatility-targeted position (the simulator's pre-registered pick), then the two adopted layers: the **floor-aware sizer** (position shrinks in proportion to the remaining distance to the floor, and is capped so a three-sigma day stays inside the daily cap) and the **daily guard** (flatten at 60% of the daily loss cap, stay flat until the reset).
* **Expected shape of success, corrected 2026-10-19:** the first simulation (both layers, 30 bps) showed the trio at 0.75x passing 99.8% of starts and keeping the account 99.7% of the time, but that rested on the guard's flatten filling exactly at the trigger. Hourly data show the day's worst point overshoots the trigger by a median 0.4 points and up to 3.7 points, and the trio's worst single day is beyond any cap at 0.75x. With the pessimistic fill (the day's worst hourly point) the same setup gives 45% / 10%; at 0.35x it gives 88% / 73% with a median 248 days to pass. The honest statement is a range, and the size that is safe against the cap is smaller than first picked. The sizes and both bounds are being recomputed in the simulator (`docs/research/assumptions-register.md`); until then no figure in this plan is a basis for a fee. Net of funding the income at the safe size is small: on a $50k account, on the order of $100-$250 a month at an 80% split.

## 3. Daily operation

1. The hourly launchd job already computes each rule's target exposure from closed bars (`lab paper run --account all`); the pilot uses the same targets, scaled by the size and the sizer, so the paper accounts and the pilot account see the same signals.
2. **Order placement** depends on the firm's automation policy (see the firm matrix): where bots are allowed, a small, separate, owner-approved order module would translate the day's target into orders on the firm's platform; where only manual trading is allowed, the owner places the orders from the printed targets. Either way the decision is at most once per UTC day, after the daily close.
3. **The guard** needs intraday monitoring: the hourly job checks the account's live equity (or, before an order module exists, the owner does) and flattens at the trigger.
4. **Records:** every target, order and fill is logged append-only, as the paper accounts are, and the weekly snapshot compares the pilot's equity with the paper account's; a gap above two percentage points stops trading until explained.

## 4. Kill switch and stop rules

The pilot stops (flat, no new orders) when any of these holds, and resumes only on the owner's word:

* intraday loss reaches 60% of the daily cap (the guard); the sizer already shrinks the position as equity nears the floor, and the review showed that a separate distance-to-floor stop only turns slow starts into lost fees, so there is no such stop;
* the data feed is stale (no closed daily bar by 02:00 UTC) or the hourly job has not run for six hours;
* the pilot's equity differs from the paper account's by more than two percentage points;
* the firm changes a rule, delays a payout, or the owner says stop.

A manual kill (flatten everything) must be possible from the firm's own interface in under a minute, and the owner tests it on the demo before the first paid attempt.

## 5. Money handling

* **Payouts:** take every payout when eligible; bank it (the profit-banking study shows banked money is the only part that cannot be lost to the sleeve). Do not scale the account with retained profit beyond the owner's cap.
* **Taxes:** payouts are income in the owner's jurisdiction; keep the firm's statements; this plan gives no tax advice.
* **Firm risk:** a fee-funded firm can deny a payout or close; the limit of one attempt at a time and banking every payout is the only protection the plan offers.

## 6. What must be true before the first fee is paid

1. Four weeks of mock evaluations (`lab paper challenge`, in the Monday snapshot) with no failed cell on the crypto trio and no drift flag.
2. The chosen firm's rule set, automation policy, funding and payout terms confirmed in writing by the firm, and matched against `docs/research/prop-firms.md`.
3. A demo account at that firm run for at least one week with the same targets, to measure the firm's spreads, funding and fills against the 30 bps and 8.6% assumptions.
4. The owner's written approval of this plan, the size, the kill switch and the order path (manual or module).

## 7. Firm matrix and the first attempt

`docs/research/prop-firms.md` (dated 2026-10-19) covers seven firms. Every one sells at least one no-clock, static-floor plan, so the sub-family fits the market. Eligible on paper (no clock, static floor, rules read on the firm's own site, bots not forbidden): HyroTrader, Crypto Fund Trader, FundedNext, Velotrade, BrightFunded; Breakout's consistency rule and SizeProp's bot policy are unverified. `lab research allocator` currently ranks HyroTrader at $50k first on value, but its pass and survival figures are the trigger-fill artifact described in section 2 and are **not** a basis for choosing yet; the ranking will be redone with both fill bounds. What already separates the firms: only Velotrade has a written, permissive API policy (DXtrade REST and WebSocket); HyroTrader's terms allow own-strategy automation but a third party reports a challenge-phase bot ban; HyroTrader caps payouts at 5% of balance and Velotrade caps the first two payouts at 20x the fee; payout reliability has no independent verification at any of the seven (Velotrade's on-chain record is three months old; Breakout is owned by Kraken). Written confirmation from the chosen firm on rules, automation, funding and payouts is a precondition (section 6).

## 8. Success and failure criteria for the pilot

* **Success:** the evaluation passed within the simulator's range (under about six months), the funded account alive after three months with at least one payout banked, and the live path inside the paper account's two-point band.
* **Failure:** a failed evaluation, a funded account breached, a payout denied, or a drift flag that cannot be explained. One failure ends the pilot; the owner decides whether a second attempt is warranted after the cause is written down.
