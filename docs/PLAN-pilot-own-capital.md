# Pilot plan: the swarm with the owner's own capital

**Amended 2026-10-21 (later that day):** the owner will fund the pilot with **$250 in USDC**; the sizer is **on** by default so the live book is the one a prop account would accept; and the owner wants API execution from their cloud, with an improvement loop linked to the lab. See `docs/PLAN-pilot-execution.md`, which changes section 4 (manual orders become phases: read-only key, dry run, live) once the owner approves it. The tools in section 8 exist (`lab paper orders|fill|pilot|alerts`).

Written 2026-10-21 at the owner's request, after the review of the swarm's hindcast and the prop simulations. This is a plan for the owner to act on and **to approve or change**; it is not financial advice, and it does not tell the owner how much to invest. Every figure marked **[owner sets]** has a default only so that the plan can be read end to end. Nothing in it is automated: no order is placed by the lab, no exchange key is held by the lab, no money moves until the owner approves this plan in writing.

The prop-firm track (`docs/MONEY-PLAN.md`, `docs/PLAN-pilot.md`) stays paused. Section 9 says when to revisit it.

## 1. Why own capital first

| | own capital, swarm | prop firm, swarm |
|---|---|---|
| what the evidence supports | a modest edge: holdout Sharpe 0.88, CAGR 14.7%, drawdown 19% (30 bps per side); research-period Sharpe 1.36 is optimistic | value per attempt negative at the two eligible firms (about -$10 to -$240 per $50k attempt after the 2026-10-21 errata), pass rate 16% to 29% a year |
| what you can lose | the capital you commit, in drawdowns of 20% to 30% | the fee, and a funded account's profit only if it survives |
| what compounds | everything | only banked payouts |
| firm risk | exchange risk only | firm rules, payouts and eligibility (unanswered) |

Own capital is the only route where the swarm's measured edge turns directly into the owner's money, and it needs no firm to say yes. (Prop figures were corrected on 2026-10-21; see `docs/research/errata.md`.)

What the evidence does **not** support, and the plan is built around it:

* A holdout of 21 months of one regime (2025-01 to 2026-09, trend-friendly: buy and hold lost money). Nothing is proven; the alpha t-statistics there are mostly below 1.
* Research-period Sharpes halved or worse out of sample (the incumbent fell from 1.18 to 0.39). Plan for a Sharpe of 0.4 to 0.9, not 1.4.
* Three months of live results cannot tell a Sharpe of 0.5 from zero. **The pilot therefore judges the process (does the real account track the paper account, at the assumed costs?), not the return, until at least 12 months.**

## 2. What the pilot trades

**Stage 1 and 2 trade crypto spot only, on Coinbase (the lab's #1 venue, US-accessible): BTC-USD and ETH-USD.** No leverage, no shorting, no perpetuals, no margin.

The swarm's target book (`lab paper report --account swarm`) also holds ETF rows (SPY, DBMF, PDBC). Those are a ballast view and need a brokerage account; they are **not** part of stages 1 and 2. The crypto part of the book is the pilot's order list: each day the target is the sum of the members' crypto exposures, as a fraction of the pilot's equity, with the remainder in cash. (A later stage may add the ETF sleeves through a brokerage; see section 10.)

**Which rule drives the book** is the owner's choice at the decision gate in section 5:

* **Default: the swarm as it runs on paper** (equal votes of the enabled members). The paper account also applies the prop floor-aware sizer's scale; it was 1.0 at the last report. For own capital the scale is optional (default off): it exists to protect a prop floor, and the owner may want the extra de-risking anyway.
* **Candidate: `gate-trailing`**, the risk reducer confirmed on the spent holdout (volatility 0.57x the swarm's, drawdown 5.6% against 18.6%, Sharpe 1.24 against 0.88). It failed the development Deflated Sharpe bar and its crypto confirmation on a longer history was weak, so it is a candidate for the forward test, not the default. Its forward evidence is what the monthly gate task collects.

## 3. Capital and limits **[owner sets]**

| item | default in this plan | note |
|---|---|---|
| Stage 0 (shakedown) capital | 1% to 2% of the pilot amount, a few hundred dollars at most | to measure real fills, fees and spreads, not to earn |
| Stage 1 capital | the pilot amount: money the owner can lose entirely without changing their life | the plan does not choose this number |
| Maximum gross exposure | 100% of pilot capital | spot only, never above 1x |
| Maximum in one coin | the swarm's own book (about 80% BTC and 20% ETH of the crypto part at the 2026-10-21 decision) | no override |
| Where the cash sits | the exchange USD balance in stages 0 and 1 | yield on idle cash comes in stage 2 |
| Taxes | every trade is a taxable event in most jurisdictions; keep every fill and statement | no tax advice here |

## 4. Daily operation (manual, no keys with the lab)

The owner places the orders; the lab prints them. This keeps the rule from `CLAUDE.md` (no orders, no keys) intact.

1. The hourly launchd job already runs `lab paper run --account all` and decides at most once per UTC day from closed bars. The pilot uses the **same** target.
2. **Each day after the swarm's decision (after 00:30 UTC), the owner runs the order sheet** (to be built, section 8): it compares the pilot's holdings with the target and prints the buys and sells, in dollars and coin, with a drift band so that tiny rebalances are skipped (fewer fills, lower cost).
3. **Pre-trade check:** each proposed order is run through `rules-guard-v2` (promoted) with the pilot's own rules: no sells above the position, no gross above 1x, no buys while halted. It catches typos and stale numbers; it is a safety net, not the strategy.
4. The owner places the order on Coinbase (limit orders where possible) and records the fill with the fill-log command (section 8).
5. Weekly (the Monday snapshot task): pilot equity against the paper account, realised cost per side, and the stop-rule check below.

## 5. Gates: what must be true before real money

| gate | earliest date | condition |
|---|---|---|
| G0 paper record | **2026-12-14** (8 weeks after the swarm account started on 2026-10-19) | no DRIFT flag after the report fix, no failed cell in `lab paper challenge`, the hourly job ran without a gap of more than 6 hours |
| G1 shakedown | 2026-12-14 to 2027-01-29 | **Stage 0** with the small amount: at least 20 trading days; realised cost per side at most 30 bps (the backtest assumption) and the real account within 2 points of paper |
| G2 forward evidence | **2027-01-29** (120 forward days since 2026-10-01) | the monthly gate task has reported ("no decision before 120 forward days"); the owner chooses the swarm or `gate-trailing`, with the forward numbers in front of them |
| G3 approval | after G1 and G2 | the owner's written approval of the capital, the limits and the stop rules in this plan |

Stage 1 starts only after all four. If G1 fails (costs above 30 bps or tracking worse than 2 points), the pilot stays in Stage 0 or stops; the cause is written down before anything is repeated.

## 6. Kill switch and stop rules

The pilot goes **flat and stops** (no new orders) when any of these holds, and resumes only on the owner's word:

* **Daily loss:** the pilot's estimated intraday loss reaches 3% of pilot equity (the swarm account's own intraday guard level; flatten, stay out until the next UTC day). Re-entry follows the next day's target.
* **Drawdown, review level:** equity 10% below its peak: the owner reviews the weekly report; no action by itself (the swarm's historical maximum drawdown is 19% to 30%, so a 10% dip is normal).
* **Drawdown, stop level:** equity 20% below its peak: flat and stop until the owner decides. This is the stop for a result worse than the holdout's drawdown; a different number is the owner's call. The prop review found that a tight distance stop only turns slow starts into losses, so there is no tight one here.
* **Tracking:** the pilot differs from the paper account by more than 2 points over any rolling 4 weeks.
* **Data:** no closed daily bar by 02:00 UTC, or the hourly job has not run for 6 hours.
* **Exchange:** withdrawals or trading halted, an outage longer than 24 hours, or any change in Coinbase terms or the owner's account status.
* **Owner:** the owner says stop.

A manual flatten (sell everything to USD) must work from the Coinbase interface in under a minute. The owner tests it with the Stage 0 money before Stage 1.

## 7. Money handling and growth

* **Do not add capital in response to a good month.** Capital changes follow the calendar in section 9, not the P&L.
* **Idle cash (stage 2):** the swarm is often partly in cash. USD on Coinbase earns nothing (the cash note, `docs/research/cash-and-profit-banking.md`); Treasury bills or a money-market fund pay about 4%, which the variants study estimates as worth about 4 points a year to the gate. Moving idle cash costs a settlement day and an ACH transfer, so it is a stage-2 decision made after the process works.
* **Profit banking:** at each quarter end the owner moves a fixed share of realised profit (default 25% **[owner sets]**) to a bank or bill balance. Only banked money is protected from the sleeve (the banking study). It slows compounding; the owner chooses the share.
* **Records:** every target, order, fill and transfer is logged append-only (the fill log and the weekly snapshot), kept for the owner's tax statements.

## 8. What the lab builds for the pilot (each needs the owner's approval; none places an order or holds a key)

1. **Order sheet** (`lab paper orders`, read-only): the pilot's holdings against today's swarm target, orders in dollars and coin, a drift band, and the rules-guard-v2 check.
2. **Fill log** (`lab paper fill`): the owner records each real fill (time, side, quantity, price, fee); append-only.
3. **Pilot report** (extends the Monday snapshot): pilot equity against paper, realised cost per side, drawdown, the stop-rule status and the next gate date.
4. **Stop alerts** (a notification, not an order): a stop rule trips, the job is stale, or the pilot has not been rebalanced for 3 days.

Each is small, tested to the lab's 100% coverage bar, and reviewed before use.

## 9. Calendar, stages and review

| date | event |
|---|---|
| now to 2026-12-14 | paper only; monthly gate-forward task (first run 2026-11-03); build the section 8 tools if approved |
| 2026-12-14 | G0; Stage 0 may start with the shakedown amount |
| 2027-01-29 | G2: forward evidence in; owner chooses swarm or `gate-trailing`; G3 approval |
| 2027-01-29 to 2027-04-23 | Stage 1, 12 weeks at the pilot amount; process review at 4, 8 and 12 weeks |
| 2027-04-23 | Stage 1 review: tracking, costs, drawdown against the band; the owner decides to continue at the same size, stop, or add idle-cash yield (stage 2) |
| 2027-10 and then yearly | return review: only now judge returns, against buy and hold, cash, and the paper record |

**Scaling rule:** capital doubles at most once per 12 months, only after the return review, only if tracking and costs held and the drawdown stayed inside the band. A bad quarter does not trigger a top-up and a good one does not either.

**Revisit the prop track** only when (a) 12 months of own-capital evidence exist, (b) the firm questions (`docs/research/firm-questions.md`) are answered in writing, and (c) a no-clock, static-floor firm with bots allowed and US eligibility is confirmed. Until then it is a lottery ticket with a fee, not part of the plan.

## 10. Open questions and risks

* **Edge risk:** the whole plan can be right about process and still earn little or lose in a regime unlike 2025-26. A trend rule bleeds in chop; the 2018 crash is in the long history.
* **Survivorship:** SOL and the ETF sleeves were chosen knowing parts of 2025-26. The pilot uses neither as a crypto order list in stages 0 and 1.
* **ETF sleeves:** they scored best on the holdout (Sharpe 1.3 to 1.8, drawdown 6% to 12%) and would diversify the pilot, but they need a brokerage account and the choice was partly informed by 2025-26. Adding them is a stage-2 decision for the owner.
* **Execution:** manual orders mean missed days. The drift band and the 3-day alert limit the damage; a missed day is logged and shows up as tracking error.
* **Exchange and custody:** Coinbase is the venue; assets left there are exposed to exchange risk. The plan does not decide custody; the owner does.
* **Taxes and legal:** the owner's. Not covered.

## 11. Decisions needed from the owner

1. The Stage 0 and Stage 1 amounts.
2. Swarm or `gate-trailing` as the default (decided at G2, with the forward numbers).
3. Whether to build the four tools in section 8.
4. The drawdown stop level (default 20%) and the profit-banking share (default 25%).
5. ~~Whether the sizer stays off for own capital~~ Decided 2026-10-21: the sizer stays **on** so the pilot trades the same book a prop account would (`--unscaled` leaves it out).

## 12. Aligning the strategy with what prop accounts can trade (owner's direction, 2026-10-22)

The owner wants the strategy to use only assets a prop account can also trade, so that what the pilot proves carries over. From `docs/research/prop-firms.md` (firm pages, read 2026):

| firm | crypto | other instruments |
|---|---|---|
| HyroTrader | USDT perpetuals on Bybit (700+ pairs) | none: no gold, no indices |
| Breakout | BTC 10x, ETH and about 25 majors 5x, others 2x to 3x | S&P500 and XYZ100 (10x), crude oil and silver (5x); no gold |
| Crypto Fund Trader | Bybit futures (550+) and 556 crypto CFDs | forex, 15 indices, 22 commodities, 25 stocks |
| FundedNext | 9 crypto CFD pairs, weekdays only | forex, indices, commodities, stocks |
| Velotrade | BTC 10x, ETH and SOL 6x, mid-caps 3x | index ETFs, commodities incl. gold, forex; swap 0.05% of notional per night |
| SizeProp | about 50 coins on Hyperliquid data | stocks, metals, oil, indices |
| BrightFunded | about 47 crypto CFDs | forex, gold, indices |

What follows for the strategy:

1. **BTC and ETH are tradable at every surveyed firm; SOL at least where the majors are listed** (Velotrade names it; verify per firm before relying on it). XRP is not named in the pages read, so it stays out. The crypto swarm is therefore already prop-aligned, and so is a SOL sleeve if the firm lists it.
2. **The ETF sleeves are not.** No firm lists BIL, DBMF or PDBC. The closest prop instruments are an S&P 500 index CFD (for SPY) and oil, gold and silver CFDs (for PDBC). DBMF (managed futures) and BIL (T-bills) have no prop equivalent; cash is simply flat.
3. **Holding costs change the answer for a prop-aligned ballast.** A swap of 0.05% a night (Velotrade) is about 18% a year on a position held all year, so a buy-and-hold ballast cannot be afforded there; only a sleeve that is in the market part of the time, with the swap priced in, could be. HyroTrader has no indices or commodities at all.
4. **So the two goals separate into lanes.**
   * *Prop lane:* crypto (BTC, ETH, SOL where listed) plus, only if a study supports it, trend sleeves on index and commodity CFDs priced with each firm's swap and commission. Required: a pre-registered study on index and commodity CFD proxies (S&P 500, crude, gold, silver) with the 32-cell no-clock static-floor family, before any such sleeve enters the swarm.
   * *Own-capital lane:* the same crypto book on Binance.US, optionally with the real ETF sleeves on a second account. These ETF sleeves are not prop-transferable, so evidence from them does not carry to a prop account.
5. **Second account for the ETF sleeves (own-capital lane only, after the crypto pilot has run).** Criteria: US-resident individual account, fractional shares by dollar amount, no commission, a documented trading API with a free paper environment, and funding by ACH. The cheapest and easiest API route found (2026-10-22) is **Alpaca** (commission-free self-directed accounts, fractional trading on about 2,000 US stocks and ETFs from $1, free paper trading); it is a regular brokerage, not tokenized. **Tokenized routes were rejected:** Kraken xStocks, Ondo, Coinbase and Robinhood exclude US persons; tokenized Treasury funds need $100,000 to $5,000,000; Dinari (the one US-eligible tokenized option found) prices its partner API from $2,000 a month and requires business KYB, so it is not usable by an individual. All of this comes from secondary sources and must be checked with each provider (including any Florida-specific terms) before an account is opened. Sleeve sizes at $250 would be $10 to $80 per fund, so this waits for the stage-2 review (2027-04-23) or a larger amount.

Owner's decisions, 2026-10-22: **yes** to the CFD-proxy study (pre-registered in `docs/research/preregistration-cfd-sleeve.md` before it runs), **yes** to an Alpaca paper account first for the own-capital ETF lane (the owner opens it; the lab holds no keys and creates no accounts), **yes** to SOL as a satellite at **10% of equity at most** (`pilot.SOL_CAP`, driven by the `sol-trend` rule, `pilot.with_sleeves`; the product is SOLUSDC on Binance.US).

**Built 2026-10-22:** `lab/execution/alpaca.py`, a read-only adapter for Alpaca's **paper** host only (no live option; `place_order` refuses unless built with `trading=True`, which nothing does yet) and `lab paper ping-alpaca`, which prints the account, market clock, positions and the four sleeve tickers' bid, ask and spread. Keys: `ALPACA_API_KEY`, `ALPACA_API_SECRET`. No ETF sleeve executor exists yet.
