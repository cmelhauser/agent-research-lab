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

## Week ending 2026-11-01 (snapshot taken 2026-11-03)

Equity figures are from the account logs (2026-10-26 close to 2026-11-01 close, the latest day the hourly job had logged when the snapshot ran). The two observation accounts (sol-trend, swarm) are reported below as last week; the Alpaca paper accounts are not covered here. One day dominates the week: on 2026-10-30 BTC fell 5.33% (81,164.09 to 76,841.07), ETH 4.95% and SOL 7.22%, and every crypto account's week is that day.

### Incumbent: sma100+voltarget

Report: status **tracking the backtest**.

| measure | value |
|---|---|
| days logged | 18 |
| equity (USD) | 9,571.15 |
| return since start | -4.29% |
| buy and hold since start | -4.19% |
| current exposure | 1 |
| trades | 1 |
| latest gap to backtest | +0.83 pp |
| largest gap to backtest | 1.03 pp |

Trades this week: none (the only trade is the 2026-10-15 buy of 0.12364 BTC at 80,840.85). Fully invested throughout.

Equity change over the week: -3.25% (9,892.16 to 9,571.15 USD); BTC buy and hold over the same days -3.25% (80,009.07 to 77,412.71). Daily moves: +0.12%, +0.65%, +0.67%, -5.33%, +0.51%, +0.24%. The report says it is tracking the backtest.

Mock evaluation: cells passed / failed / open 0 / 32 / 0 (failed cells: caps 3%, 5%; floors 6%, 10%); worst day -5.33%; drawdown from the peak 8.04%; 3 qualifying days. The 2026-10-30 day at full size breached both daily caps, so the 16 cells that were still open last week are now failed.

### Shadow: btc+eth-ensemble

Report: status **tracking the backtest**.

| measure | value |
|---|---|
| days logged | 17 |
| equity (USD) | 9,399.63 |
| return since start | -6.00% |
| trades | 20 |
| latest gap to backtest | -0.72 pp |
| largest gap to backtest | 1.29 pp |

Trades this week (date, side, asset, quantity, price):
- 2026-10-27 sell ETH-USD 0.51370 at 2,323.32 (ETH target 0.75 to 0.5)
- 2026-10-28 sell BTC-USD 0.00009 at 80,585.95; buy ETH-USD 0.50746 at 2,343.42 (ETH target back to 0.75)
- 2026-10-29 sell BTC-USD 0.00008 at 81,123.51
- 2026-10-30 buy BTC-USD 0.00064 at 76,879.49; sell ETH-USD 0.49990 at 2,236.51 (ETH target 0.75 to 0.5)
- 2026-11-01 sell BTC-USD 0.00009 at 77,374.00; sell ETH-USD 0.00339 at 2,251.23

Equity change over the week: -2.62% (9,652.58 to 9,399.63 USD). Half BTC and half ETH held from 2026-10-26 prices would have been -3.24% (BTC -3.25%, ETH -3.23%), computed from the equity log. The ETH target flipped between 0.75 and 0.5 three times this week (the two averaged SMA windows disagree), which is why 8 of the 20 trades are from this week. The report says it is tracking the backtest.

Mock evaluation: cells passed / failed / open 0 / 24 / 8 (failed cells: caps 3%, 5%; floors 6%, 10%); worst day -3.87%; drawdown from the peak 7.09%; 2 qualifying days.

### dollar-weak

Report: status **tracking the backtest**.

| measure | value |
|---|---|
| days logged | 17 |
| equity (USD) | 10,000.00 |
| return since start | 0.00% |
| trades | 0 |
| dollar flag today (1 = long) | 0 |
| latest dollar value used | 2026-10-23 |
| latest gap to backtest | 0 |
| largest gap to backtest | 0 |

Trades this week: none; the flag has been 0 (cash) since the start. The dollar index value used moved from 2026-10-16 to 2026-10-23 on 2026-10-27 (the FRED series lags by about a week).

Equity change over the week: 0.00%, against -3.24% for half BTC and half ETH held over the same days. The report says it is tracking the backtest.

Mock evaluation: cells passed / failed / open 0 / 0 / 32; worst day 0.00%; drawdown 0.

### Diversifier ETF

Report: status **tracking the backtest**.

| measure | value |
|---|---|
| days logged | 11 |
| equity (USD) | 9,959.18 |
| return since start | -0.41% |
| trades | 16 |
| holdings | BIL 50%, DBMF 33%, PDBC 8%, SPY 8% |
| latest gap to backtest | -0.002 pp |
| largest gap to backtest | 0.002 pp |

Trades this week (weight changes): 2026-10-30 BIL -0.0014, DBMF +0.0014; 2026-10-31 BIL -0.0023, DBMF +0.0011, SPY +0.0011. Small rebalances only; the sleeves' holdings did not change.

Equity change over the week: -0.42% (10,001.57 on the 2026-10-23 bar to 9,959.18 on the 2026-10-30 bar; the log lags the market by one to two days, so the 2026-11-02 bar is not in yet). The report says it is tracking the sleeves' backtest (gap 0.002 pp).

Mock evaluation: cells passed / failed / open 0 / 0 / 32; worst day -0.54%; drawdown 0.69%.

### Observation accounts

- sol-trend (started 2026-10-20, not in the swarm vote): equity 9,312.28, -6.88% since start against SOL buy and hold -8.61%; -4.60% this week against SOL -5.99% (101.32 to 95.25). The volatility target cut the exposure from 0.75 to 0.47 on 2026-10-30 (sell 25.84 SOL at 94.83); 11 trades in all, 4 this week. Tracking the backtest (gap 0.21 pp). Mock evaluation 0 / 32 / 0 (worst day -5.44% on 2026-10-30 breached both daily caps, so every cell fails whatever its floor), drawdown 8.43%.
- swarm (equal votes from four members, 14 days logged): equity 9,762.41, -2.38% since start, -1.59% this week; its 2026-10-30 day was -2.27% after the sizer (members' blended return -2.37%), under the 5% cap. The size scale has fallen from 0.92 to 0.75 and the distance to the 10% floor is 7.6% of start; no cap breaches, intraday guard never fired. Mock evaluation 0 / 0 / 32, worst day -2.27%, drawdown 3.95%. Target book now BTC 26%, ETH 5%, DBMF 6%, PDBC 2%, SPY 2%.

### Across the accounts

Returns since each account's own start: incumbent -4.29%, shadow -6.00%, dollar-weak 0.00%, diversifier ETF -0.41%, sol-trend -6.88%, swarm -2.38%. Over this week alone (all accounts were running): incumbent -3.25%, shadow -2.62%, dollar-weak 0.00%, diversifier ETF -0.42%, sol-trend -4.60%, swarm -1.59%. No report says DRIFT; every gap to its backtest is under 1.3 pp.

STRC watch (watch-only: no position is held and this is not advice): last close 99.28 on 2026-11-02; +0.1% over five trading days; -0.8% from its highest close (100.07); lowest close 74.57; 53 closes below 95; last dividend 0.03 per share on 2026-10-30 (as the Yahoo feed reports it).

Research digest, pull requests merged into main in the last seven days (2026-10-27 to 2026-11-02; 17 in all):
- #123 fix(data): Coinbase INTX funding moved to api-n5e1.coinbase.com
- #122 Property tests: executor idempotence and order limits
- #121 Mutation review: the rest of prop.py and the Alpaca adapter; mutation.sh runs whole
- #120 Funding-rate regime filters: none of 8 join
- #119 Calendar and flow schedules: none of 12 join
- #118 Agent housekeeping: retire command, trading re-locks, eight retirements
- #117 Property tests: signals are truncation invariant
- #116 Holdout rule v2 in code
- #115 Volatility-normalised memory scores: code and report (trials 162-163)
- #114 Volatility-normalised memory scores: no replacement
- #113 Aligned breadth agent: does not qualify
- #112 Forward test of four-coin and xrp-sol-trend
- #111 P6 per-coin caps at cap/n: not adopted
- #110 On-chain filters on the trend rule: none of 13 join
- #109 Derivatives holdout: BTC longs-crowded filter rejected
- #108 Perpetual-market filters on the trend rule: BTC longs-crowded filter joins (2 of 18)
- #105 Paper trading weekly snapshot 2026-10-26

Still open: #124 docs: repository review of 2026-10-31.

Nothing above is evidence of an edge or of its absence. Under three weeks of data at most; the plan calls for four to eight weeks before real money is even discussed. The mock-evaluation cells are a full-size, daily-close view: a single -5% day fails every cap for an account held at full size, which is what the prop sizer in the swarm exists to prevent.

## Snapshot 2026-11-04 (two days after the 2026-11-03 snapshot; rows 2026-10-28 to 2026-11-04)

This run was fired by the scheduler on a Wednesday, one day after the previous snapshot, so it overlaps that section. It is kept because the state changed: the hourly job did not run between 2026-11-01 08:20 UTC and 2026-11-04 14:58 UTC (the machine was off or asleep; `data/logs/paper.log` has no entry in between), so no account has a decision or an equity row dated 2026-11-02 or 2026-11-03, and every account's newest row is dated 2026-11-04 but was logged at 14:58 UTC instead of the usual 00:20 UTC. "The week" below is the seven logged days 2026-10-28 to 2026-11-04 (five rows); "since the last snapshot" is the 2026-11-01 row to the 2026-11-04 row.

**The incumbent's report says DRIFT: investigate.** The gap to the backtest jumped from +0.83 pp (2026-11-01 row) to +3.16 pp (2026-11-04 row). Checked against the equity log and the stored Coinbase daily bars:
- The paper account's exposure was 1.0 on every logged day and the rule's backtested target was 1.0 on every bar from 2026-10-27 to 2026-11-03, so the two held the same position through the missed days.
- A paper row dated D is normally logged at about 00:20 UTC, at a price close to day D-1's close, and the report compares it with the backtest's equity at the start of day D. Today's row was logged at 14:58 UTC at 79,112.42, which is 2.30% above the 2026-11-03 close of 77,336.75 that the backtest's 2026-11-04 value is marked at.
- Marked at that close, the paper equity would be 9,561.7 USD against the backtest's 9,481.46, a gap of +0.85 pp, the same as before. The remaining +0.85 pp is the standing entry-price difference from 2026-10-15.
- So the 3.16 pp is the late row's intraday price, not a different decision. It should fall back to about 0.8 pp at the next 00:20 UTC row, but the "largest gap" measure keeps the maximum over the whole log, so the DRIFT flag will stay on the incumbent's report until that measure is given a different definition or the row is accepted as an artifact (owner's call; the account files are not edited).

The same timing lifted the shadow's gap to +1.24 pp and sol-trend's to +1.37 pp, both under the 2 pp limit.

### Incumbent: sma100+voltarget

Report: status **DRIFT: investigate** (explained above).

| measure | value |
|---|---|
| days logged | 19 |
| equity (USD) | 9,781.30 |
| return since start | -2.19% |
| buy and hold since start | -2.09% |
| current exposure | 1 |
| trades | 1 |
| latest gap to backtest | +3.16 pp |
| largest gap to backtest | 3.16 pp |

Trades this week: none (the only trade is still the 2026-10-15 buy of 0.12364 BTC at 80,840.85). Fully invested throughout; today's decision was target 1.000 at 79,112.42, no trade.

Equity change over the week: -1.88% (9,968.47 on the 2026-10-28 row to 9,781.30); BTC buy and hold over the same rows -1.88% (80,626.26 to 79,112.42). Since the last snapshot: +2.20%, BTC +2.20%. Tracking is as above: same position as the backtest, gap inflated by the late row.

Mock evaluation: cells passed / failed / open 0 / 32 / 0 (failed cells: caps 3%, 5%; floors 6%, 10%); worst day -5.33% (2026-10-30 row); drawdown from the peak 6.02%; 4 qualifying days.

### Shadow: btc+eth-ensemble

Report: status **tracking the backtest**.

| measure | value |
|---|---|
| days logged | 18 |
| equity (USD) | 9,601.16 |
| return since start | -3.99% |
| trades | 22 |
| latest gap to backtest | +1.24 pp |
| largest gap to backtest | 1.29 pp |

Trades this week (date, side, asset, quantity, price):
- 2026-10-28 sell BTC-USD 0.00009 at 80,585.95; buy ETH-USD 0.50746 at 2,343.42 (ETH target 0.5 to 0.75)
- 2026-10-29 sell BTC-USD 0.00008 at 81,123.51
- 2026-10-30 buy BTC-USD 0.00064 at 76,879.49; sell ETH-USD 0.49990 at 2,236.51 (ETH target 0.75 to 0.5)
- 2026-11-01 sell BTC-USD 0.00009 at 77,374.00; sell ETH-USD 0.00339 at 2,251.23
- 2026-11-04 sell BTC-USD 0.00025 at 79,075.06; sell ETH-USD 0.02600 at 2,370.63 (rebalance; targets unchanged at BTC 0.75, ETH 0.5)

Equity change over the week: -0.94% (9,691.92 to 9,601.16 USD); half BTC and half ETH held from the 2026-10-28 row's prices would have been -0.31% (BTC -1.88%, ETH +1.26%). Since the last snapshot: +2.14% against +3.75% for the half-and-half hold (BTC +2.20%, ETH +5.30%), the difference being the ETH exposure at 0.5 rather than 0.75. The report says it is tracking the backtest.

Mock evaluation: cells passed / failed / open 0 / 24 / 8 (failed cells: caps 3%, 5%; floors 6%, 10%); worst day -3.87%; drawdown from the peak 5.10%; 3 qualifying days.

### dollar-weak

Report: status **tracking the backtest**.

| measure | value |
|---|---|
| days logged | 18 |
| equity (USD) | 10,000.00 |
| return since start | 0.00% |
| trades | 0 |
| dollar flag today (1 = long) | 0 |
| latest dollar value used | 2026-10-30 |
| latest gap to backtest | 0 |
| largest gap to backtest | 0 |

Trades this week: none; the flag has been 0 (cash) since the start. The dollar index value used moved from 2026-10-23 to 2026-10-30 on today's run.

Equity change over the week: 0.00%, against -0.31% for half BTC and half ETH held over the same rows (+3.75% since the last snapshot). The report says it is tracking the backtest.

Mock evaluation: cells passed / failed / open 0 / 0 / 32; worst day 0.00%; drawdown 0.

### Diversifier ETF

Report: status **tracking the backtest**.

| measure | value |
|---|---|
| days logged | 12 |
| equity (USD) | 9,890.71 |
| return since start | -1.09% |
| trades | 18 |
| holdings | BIL 50%, DBMF 33%, PDBC 8%, SPY 8% |
| latest gap to backtest | -0.003 pp |
| largest gap to backtest | 0.003 pp |

Trades this week (weight changes): 2026-10-30 BIL -0.0014, DBMF +0.0014; 2026-10-31 BIL -0.0023, DBMF +0.0011, SPY +0.0011; 2026-11-04 BIL -0.0019, PDBC +0.0023. Small rebalances only; the sleeves' holdings did not change.

Equity change over the week: -1.18% (10,008.83 on the 2026-10-27 bar to 9,890.71 on the 2026-11-03 bar). Since the last snapshot: -0.69% (the 2026-10-30 bar to the 2026-11-03 bar; the 2026-11-02 bar was never logged on its own because the job did not run that day, so the step covers two trading days). The report says it is tracking the sleeves' backtest (gap 0.003 pp).

Mock evaluation: cells passed / failed / open 0 / 0 / 32; worst day -0.69%; drawdown 1.38%.

### Observation accounts

- sol-trend (started 2026-10-20, not in the swarm vote): equity 9,298.90, -7.01% since start against SOL buy and hold -8.89%; -4.57% this week against SOL -6.06% (101.09 to 94.96 across the rows); -0.14% since the last snapshot against SOL -0.30%. Exposure 0.47 (the volatility target has not restored it); 12 trades in all, 5 this week (2026-10-29 sell 0.166 at 102.21; 2026-10-30 sell 25.843 at 94.83; 2026-10-31 sell 0.698 at 96.14; 2026-11-01 buy 0.384 at 95.30; 2026-11-04 buy 0.530 at 95.01). Tracking the backtest (gap +1.37 pp, lifted by the late row as above). Mock evaluation 0 / 32 / 0, worst day -5.44%, drawdown 8.57%.
- swarm (equal votes from four members, 15 days logged): equity 9,830.37, -1.70% since start, -1.16% this week, +0.70% since the last snapshot. Size scale 0.83, distance to the 10% floor 8.3% of start; no cap breaches, intraday guard never fired (today's check estimated a +0.91% move). Mock evaluation 0 / 0 / 32, worst day -2.27%, drawdown 3.28%. Target book BTC 29%, ETH 5%, DBMF 7%, PDBC 2%, SPY 2%.

### Across the accounts

Returns since each account's own start: incumbent -2.19%, shadow -3.99%, dollar-weak 0.00%, diversifier ETF -1.09%, sol-trend -7.01%, swarm -1.70%. Over the week's rows: incumbent -1.88%, shadow -0.94%, dollar-weak 0.00%, diversifier ETF -1.18%, sol-trend -4.57%, swarm -1.16%. One report says DRIFT (the incumbent), traced above to the late row; no account changed position differently from its rule.

STRC watch (watch-only: no position is held and this is not advice): last close 99.93 on 2026-11-03; +0.4% over five trading days; -0.1% from its highest close (100.07); lowest close 74.57; 53 closes below 95; last dividend 0.03 per share on 2026-10-30 (as the Yahoo feed reports it).

Research digest, pull requests merged into main in the last seven days (2026-10-28 to 2026-11-04; 12 in all, none since 2026-10-31):
- #123 fix(data): Coinbase INTX funding moved to api-n5e1.coinbase.com
- #122 Property tests: executor idempotence and order limits
- #121 Mutation review: the rest of prop.py and the Alpaca adapter; mutation.sh runs whole
- #120 Funding-rate regime filters: none of 8 join
- #119 Calendar and flow schedules: none of 12 join
- #118 Agent housekeeping: retire command, trading re-locks, eight retirements
- #117 Property tests: signals are truncation invariant
- #116 Holdout rule v2 in code
- #115 Volatility-normalised memory scores: code and report (trials 162-163)
- #114 Volatility-normalised memory scores: no replacement
- #113 Aligned breadth agent: does not qualify
- #112 Forward test of four-coin and xrp-sol-trend

Still open: #125 Paper trading weekly snapshot 2026-11-03 (this branch builds on it). #124 (docs: repository review of 2026-10-31) was merged at 15:01 UTC on 2026-11-04, while this snapshot was being written.

Nothing above is evidence of an edge or of its absence. Three weeks of data at most, with two decision days missed; the plan calls for four to eight weeks before real money is even discussed.
