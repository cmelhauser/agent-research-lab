# Pilot plan: a first paid prop-firm evaluation

Written 2026-10-19 (milestone P4 of `docs/PLAN-prop.md`). This is a plan for the owner to act on; nothing in it is automated, no fee is paid by the lab, no key is held by the lab, and no code that places orders exists or will be written until the owner approves this plan in writing, with the position limits and the kill switch below.

## 1. Limits set by the owner

* **Never more than $100,000 of account size at any one firm.** The allocator refuses larger sizes in code (`MAX_PER_FIRM`).
* **Pilot sizes $25k or $50k**, chosen by the allocator's value per attempt; the $100k size only after a pilot account has been funded and paid out at least once.
* **One paid attempt at a time.** A second firm is considered only after the first attempt is funded or has failed. Fees at risk at any moment: one evaluation fee (roughly $200-$550 at the pilot sizes, per the firm table).
* **Firms with no time limit and a static floor only**, verified in writing with the firm before any fee is paid (rule set, automation policy, funding, payout terms).

## 2. The strategy and its sizing

* **Base strategy:** the crypto trio (the incumbent `sma100+voltarget`, the shadow `btc+eth-ensemble` and `dollar-weak`, equal thirds), which is the only set with out-of-sample support (two of its three rules passed one-shot holdouts; the third is the benchmark rule). The short side was tested and rejected (P3).
* **Size:** 0.75x of the rules' own volatility-targeted position (the simulator's pre-registered pick), then the two adopted layers: the **floor-aware sizer** (position shrinks in proportion to the remaining distance to the floor, and is capped so a three-sigma day stays inside the daily cap) and the **daily guard** (flatten at 60% of the daily loss cap, stay flat until the reset).
* **Expected shape of success:** in the simulator's decision sub-family at 30 bps per side the trio with both layers passes about 99% of starts in a median of 89 days and keeps the account a year 99.7% of the time; after perpetual funding (about 8.6% of capital a year on the long side in 2020-24) the net monthly return is roughly 0.5-1%. On a $50k account at an 80% split that is on the order of $200-$400 a month. These are simulation figures on the history the rules were selected on; the live mock evaluations (`lab paper challenge`) are the evidence that counts.

## 3. Daily operation

1. The hourly launchd job already computes each rule's target exposure from closed bars (`lab paper run --account all`); the pilot uses the same targets, scaled by the size and the sizer, so the paper accounts and the pilot account see the same signals.
2. **Order placement** depends on the firm's automation policy (see the firm matrix): where bots are allowed, a small, separate, owner-approved order module would translate the day's target into orders on the firm's platform; where only manual trading is allowed, the owner places the orders from the printed targets. Either way the decision is at most once per UTC day, after the daily close.
3. **The guard** needs intraday monitoring: the hourly job checks the account's live equity (or, before an order module exists, the owner does) and flattens at the trigger.
4. **Records:** every target, order and fill is logged append-only, as the paper accounts are, and the weekly snapshot compares the pilot's equity with the paper account's; a gap above two percentage points stops trading until explained.

## 4. Kill switch and stop rules

The pilot stops (flat, no new orders) when any of these holds, and resumes only on the owner's word:

* intraday loss reaches 60% of the daily cap (the guard), or the distance to the floor falls below 25% of its initial distance;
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

To be filled from `docs/research/prop-firms.md` and `lab research allocator` once the firm research is in: the eligible firms (no clock, static floor, bots not forbidden, rules verified), the recommended first attempt and its fee, and the fallback firm.

## 8. Success and failure criteria for the pilot

* **Success:** the evaluation passed within the simulator's range (under about six months), the funded account alive after three months with at least one payout banked, and the live path inside the paper account's two-point band.
* **Failure:** a failed evaluation, a funded account breached, a payout denied, or a drift flag that cannot be explained. One failure ends the pilot; the owner decides whether a second attempt is warranted after the cause is written down.
