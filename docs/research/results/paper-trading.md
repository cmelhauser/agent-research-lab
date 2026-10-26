# Paper trading: weekly snapshots

Four simulated paper accounts, each started with 10,000 USD. **No real orders are placed, no exchange keys exist, nothing here is advice.** The account files live in the gitignored `paper/` folders and are written only by the hourly launchd job; this file copies what `lab paper report --account all` and `lab paper challenge --account all` printed on the snapshot day.

| account | rule | started |
|---|---|---|
| incumbent (`paper/sma100-voltarget/`) | `sma100+voltarget` on BTC-USD | 2026-10-15 |
| shadow (`paper/btc-eth-ensemble/`) | `btc+eth-ensemble`, half BTC-USD and half ETH-USD | 2026-10-16 |
| dollar-weak (`paper/dollar-weak/`) | BTC and ETH, long while the broad dollar index is below its 100-observation average | 2026-10-16 |
| diversifier ETF (`paper/diversifier-etf/`) | `defensive-trend`, `faber-4`, `managed-futures`, a third each | 2026-10-18 |

The report flags a gap above two percentage points to the rule's own backtest as DRIFT. Four to eight weeks of paper trading are needed before the numbers mean anything; a single week says nothing about an edge.

## Week ending 2026-10-19

First snapshot. Every account started during this week, so "this week" and "since start" are the same period.

### Incumbent: sma100+voltarget

Report (`lab paper report`): status **tracking the backtest**.

| measure | value |
|---|---|
| days logged | 5 |
| equity (USD) | 10,133.79 |
| return since start | +1.34% |
| buy and hold since start | +1.44% |
| current exposure | 1 |
| trades | 1 |
| latest gap to backtest | +1.57 pp |
| largest gap to backtest | +1.57 pp |

Trades this week: 2026-10-15 buy 0.12364 BTC at 80,840.85 (fee 5.00 USD). Fully invested since.

Equity change over the week: +1.34% from 10,000 to 10,133.79 USD, against +1.44% for buy and hold over the same days. Day by day the account moved exactly with BTC (+1.79%, -0.94%, -0.13%, +0.74%); the difference is the entry fee and slippage. The report says it is tracking the backtest; the 1.57 pp gap is below the 2 pp DRIFT line but is the largest of the four accounts and should be watched next week.

Mock evaluation (`lab paper challenge`): cells passed / failed / open 0 / 0 / 32; worst day -0.94%; drawdown from the peak 0.34%; one qualifying day (at least +0.8%).

### Shadow: btc+eth-ensemble

Report: status **tracking the backtest**.

| measure | value |
|---|---|
| days logged | 4 |
| equity (USD) | 9,869.06 |
| return since start | -1.31% |
| trades | 5 |
| latest gap to backtest | -0.29 pp |
| largest gap to backtest | +0.73 pp |

Trades this week:

| date | side | asset | quantity | price |
|---|---|---|---|---|
| 2026-10-16 | buy | BTC-USD | 0.06067 | 82,375.76 |
| 2026-10-16 | buy | ETH-USD | 1.38943 | 2,474.76 |
| 2026-10-17 | buy | ETH-USD | 0.01030 | 2,418.86 |
| 2026-10-18 | buy | ETH-USD | 0.00723 | 2,400.22 |
| 2026-10-19 | buy | ETH-USD | 0.12198 | 2,403.10 |

The BTC leg is fully invested; the ETH leg's volatility target rose from 0.69 to 0.75 over the week, so it added a little ETH each day and still holds about 1,224 USD of cash.

Equity change over the week: -1.31% from 10,000 to 9,869.06 USD. Holding half BTC and half ETH from the first logged prices would have been -1.67% (BTC -0.45%, ETH -2.90%); the report does not print a buy-and-hold line for this account, so that figure is computed from the equity log. The report says it is tracking the backtest.

Mock evaluation: cells passed / failed / open 0 / 0 / 32; worst day -1.30%; drawdown from the peak 1.23%; no qualifying day yet.

### dollar-weak

Report: status **tracking the backtest**.

| measure | value |
|---|---|
| days logged | 4 |
| equity (USD) | 10,000.00 |
| return since start | 0.00% |
| trades | 0 |
| dollar flag today (1 = long) | 0 |
| latest dollar value used | 2026-10-09 |
| latest gap to backtest | 0 |
| largest gap to backtest | 0 |

Trades this week: none. The dollar flag has been 0 (in cash) every day since the account started.

Equity change over the week: 0.00%, against -0.07% for half BTC and half ETH held from the first logged prices (BTC +0.39%, ETH -0.53%). The report says it is tracking the backtest. Note that the newest broad-dollar-index value it used is dated 2026-10-09; the index is published with a lag, so the flag is always about a week behind.

Mock evaluation: cells passed / failed / open 0 / 0 / 32; worst day 0.00%; drawdown 0.

### Diversifier ETF

Report: "Not enough days yet (1 logged). Check back tomorrow." The challenge report also says not enough days logged, so there is no tracking verdict and no mock-evaluation line this week.

Trades (weight changes) on 2026-10-18, from the 2026-10-16 bar: BIL -0.500, DBMF +0.333, PDBC +0.083, SPY +0.083. Holdings after: BIL 0.500, DBMF 0.333, PDBC 0.083, SPY 0.083.

Equity change over the week: -0.10% from 10,000 to 9,990.00 USD, which is the fee and slippage on the opening turnover; the sleeves' backtest comparison is not printed until more days are logged.

### Across the accounts

Since the latest account started (2026-10-18, one trading day): incumbent +0.74%, shadow +0.41%, dollar-weak 0.00%, ETF account not yet measurable (one logged row).

STRC watch (watch-only: no position is held and this is not advice): last close 98.57 on 2026-10-16; -1.1% over five trading days; -1.5% from its highest close (100.07); lowest close 74.57; 53 closes below 95; last dividend 0.50 per share on 2026-10-15.

Research digest, pull requests merged into main in the last seven days (2026-10-12 to 2026-10-19), none open:

- #47 Firm allocator and pilot plan (P4): firm research matrix, nearest-cell scoring, owner's $100k cap
- #46 No-trade band (trial 57): pre-registered, not supported
- #45 lab paper challenge: mock evaluations of the paper accounts (P5 view)
- #44 Short-side trend rule (P3): pre-registered, does not earn a place
- #43 Production audit: docs, skills, help text, exit codes, packaging and test tripwires
- #42 Prop layers (P2): floor-aware sizer and intraday guard through the rule family
- #41 Run the portability job on demand only
- #40 Challenge simulator (P1): strategies through the prop-firm rule family
- #39 Prop-firm plan (docs only)
- #38 Hypothetical four-account ensemble report (vs buy and hold)
- #37 Pre-register a forward-in-time test of the spot-ETF activity agent
- #36 Diversifier ETF paper account (three confirmed sleeves, one simulated account)
- #35 Third batch of signal agents: macro filters, USDC liquidity, GBTC premium, XRP (pre-registered; holdout did not confirm)
- #34 Name the copyright holder as Christopher Melhauser (GitHub: cmelhauser)
- #33 Sleeves holdout: all three diversifier sleeves confirmed (one-shot, pre-registered)

Nothing above is evidence of an edge. Five days or fewer per account; the plan calls for four to eight weeks before real money is even discussed.

## Week ending 2026-10-26

Equity figures are from the account logs (2026-10-19 close to 2026-10-26 close). Two accounts not in the header table are also reported below as observation accounts (sol-trend, swarm); the Alpaca paper accounts are not covered here.

### Incumbent: sma100+voltarget

Report: status **tracking the backtest**.

| measure | value |
|---|---|
| days logged | 12 |
| equity (USD) | 9,892.16 |
| return since start | -1.08% |
| buy and hold since start | -0.98% |
| current exposure | 1 |
| trades | 1 |
| latest gap to backtest | +0.79 pp |
| largest gap to backtest | 1.03 pp |

Trades this week: none (the only trade is the 2026-10-15 buy of 0.12364 BTC at 80,840.85).

Equity change over the week: -2.38% (10,133.79 to 9,892.16 USD); BTC buy and hold over the same days -2.38% (81,963.39 to 80,009.07). The report says it is tracking the backtest.

Mock evaluation: cells passed / failed / open 0 / 16 / 16; worst day -3.67%; drawdown from the peak 4.95%; 3 qualifying days.

### Shadow: btc+eth-ensemble

Report: status **tracking the backtest**.

| measure | value |
|---|---|
| days logged | 11 |
| equity (USD) | 9,652.58 |
| return since start | -3.47% |
| trades | 12 |
| latest gap to backtest | -0.71 pp |
| largest gap to backtest | 1.06 pp |

Trades this week (date, side, asset, quantity, price):
- 2026-10-19 buy ETH-USD 0.12198 at 2,403.10
- 2026-10-21 sell ETH-USD 0.00763 at 2,449.78
- 2026-10-22 sell ETH-USD 0.00390 at 2,475.12
- 2026-10-23 sell BTC-USD 0.01517 at 81,059.89 (BTC target 1.0 to 0.75); buy ETH-USD 0.01459 at 2,385.76
- 2026-10-25 buy ETH-USD 0.00518 at 2,353.91
- 2026-10-26 buy BTC-USD 0.00015 at 80,049.07; buy ETH-USD 0.00416 at 2,328.69

Equity change over the week: -2.19% (9,869.06 to 9,652.58 USD). Half BTC and half ETH held from 2026-10-19 prices would have been -2.74% (BTC -2.38%, ETH -3.10%), computed from the equity log. The report says it is tracking the backtest.

Mock evaluation: cells passed / failed / open 0 / 16 / 16 (failed cells: caps 3%; floors 6%, 10%); worst day -3.24%; drawdown from the peak 4.59%; 2 qualifying days.

### dollar-weak

Report: status **tracking the backtest**.

| measure | value |
|---|---|
| days logged | 11 |
| equity (USD) | 10,000.00 |
| return since start | 0.00% |
| trades | 0 |
| dollar flag today (1 = long) | 0 |
| latest dollar value used | 2026-10-16 |
| latest gap to backtest | 0 |
| largest gap to backtest | 0 |

Trades this week: none; the flag has been 0 (cash) throughout.

Equity change over the week: 0.00%, against -2.74% for half BTC and half ETH held over the same days. The report says it is tracking the backtest.

Mock evaluation: cells passed / failed / open 0 / 0 / 32; worst day 0.00%; drawdown 0.

### Diversifier ETF

Report: status **tracking the backtest**.

| measure | value |
|---|---|
| days logged | 6 |
| equity (USD) | 10,001.57 |
| return since start | +0.02% |
| trades | 11 |
| holdings | BIL 50%, DBMF 33%, PDBC 8%, SPY 8% |
| latest gap to backtest | -0.001 pp |
| largest gap to backtest | 0.001 pp |

Trades this week (weight changes): 2026-10-21 BIL +0.0014, DBMF -0.0017; 2026-10-24 BIL -0.0027, DBMF +0.0028; 2026-10-25 BIL +0.0017, DBMF -0.0015, PDBC -0.0010. Small rebalances only.

Equity change over the week: +0.12% (9,990.00 on 2026-10-18 to 10,001.57 on 2026-10-25; the log lags by about two days). The report says it is tracking the sleeves' backtest.

Mock evaluation: cells passed / failed / open 0 / 0 / 32; worst day -0.54%; drawdown 0.17%.

### Observation accounts

- sol-trend (started 2026-10-20, not in the swarm vote): equity 9,761.18, -2.39% since start against SOL buy and hold -2.78%; exposure 0.75; 7 small trades; tracking the backtest; mock evaluation 0 / 0 / 32, worst day -2.47%, drawdown 4.02%.
- swarm (equal votes from four members, 8 days logged): equity 9,920.43, -0.80% since start; latest size scale 0.92; distance to the 10% floor 9.2% of start; no cap breaches, intraday guard never fired; mock evaluation 0 / 0 / 32, worst day -1.70%, drawdown 2.39%.

### Across the accounts

Returns since each account's own start: incumbent -1.08%, shadow -3.47%, dollar-weak 0.00%, diversifier ETF +0.02%, sol-trend -2.39%, swarm -0.80%. The accounts started on different days, so these are not like-for-like. No report says DRIFT.

STRC watch (watch-only: no position is held and this is not advice): last close 99.36 on 2026-10-23; +0.8% over five trading days; -0.7% from its highest close (100.07); lowest close 74.57; 53 closes below 95; last dividend 0.50 per share on 2026-10-15.

Research digest, pull requests merged into main in the last seven days (15 shown by the listing; the list cap may hide earlier ones):
- #103 Two Alpaca paper accounts: stock for ETF sleeves, crypto standing in for the Binance.US pilot
- #102 Hourly job: ETF sleeves on the first Alpaca account, not the whole swarm book
- #101 The whole swarm book on the Alpaca paper account for the trial period
- #100 Regenerate hypothetical-ensemble (corrected ties); update plan figures
- #99 Plan status as of 2026-10-23
- #98 New return sources: what is closed and what to test first
- #97 Romano-Wolf over the agent pool (0 of 25 beat the equal mix) and holdout rule v2
- #96 Property-based tests (Hypothesis) for the lab's invariants
- #95 Idle-cash yield: researched, not worth building at $250
- #94 Mutation testing of the performance statistics (28 survivors cut to 8 reviewed)
- #93 lab paper shortfall: the pilot's cost, missed orders and tracking gap against the model
- #92 Firm terms from the firms' own pages: HyroTrader allows US residents and own-strategy bots
- #91 lab paper etf-orders: the ETF sleeves on the Alpaca paper account
- #90 ping-alpaca --expect-account: refuse a key from another paper account
- #89 Plan: the big picture for a profitable swarm and a prop pass

Still open: #104 Staleness pass: docstrings everywhere (enforced), docs refreshed, NEXT_STEPS.md.

Nothing above is evidence of an edge. About two weeks of data at most; the plan calls for four to eight weeks before real money is even discussed.
