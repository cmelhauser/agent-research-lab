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
