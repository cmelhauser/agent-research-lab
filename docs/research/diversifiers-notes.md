# Diversifiers and hedges for a crypto trend ensemble (subagent research, 2026-10-16; unverified; not investment advice)

Compiled by a research subagent from about 25 public sources plus its own descriptive check on Yahoo daily data (BTC-USD against 30+ ETFs, through 2026-09-21). Treat as leads. The subagent's windows and correlations were looked at before the rules below were chosen, so the sleeve choice is not blind; the study that follows uses only data up to 2024-12-31.

## Findings

- **Correlation with Bitcoin (weekly returns, 2019-24; 2022 in brackets):** T-bills (BIL) 0.00 (-0.01); Treasuries SHY 0.02, IEF 0.00 (-0.12), TLT -0.01; gold (GLD) 0.18 (0.12); US equities (SPY) 0.22 (0.44); minimum volatility USMV 0.17; the dollar (UUP) -0.21 (-0.14); managed futures DBMF 0.13, KMLM 0.06; commodities PDBC 0.18; Swiss franc and yen about 0.06. Equity correlations rise toward 0.4 to 0.5 in stress.
- **Behaviour in Bitcoin drawdowns varied:** 2018 (-76%): the dollar and utilities held, gold fell. March 2020 (-46%): Treasuries rose, equities and gold fell. Nov 2021 to Nov 2022 (-77%): the dollar, managed futures and commodities rose; Treasuries, aggregate bonds, equities and gold fell. Oct 2025 to Jun 2026 (-53%): cash, the dollar, managed futures and commodities rose, equities rose too. Only T-bills never fell. Gold was not a reliable hedge and bonds failed in 2022.
- **Trend rules on non-crypto assets cut drawdowns more than they add return** (Faber's 10-month average, Antonacci's 12-month absolute momentum, Hurst, Ooi and Pedersen's century of trend); the studies are long-history and mostly futures-based, and several authors have a product interest.
- **Published evidence on adding stock, bond or gold trend sleeves to a crypto trend book is thin.** Risk parity needs leverage to pay.

## Shortlist

BIL (cash, fallback), IEF (Treasuries, only with a trend gate), GLD (gold), SPY (booster, not a hedge), UUP (dollar; overlaps the existing dollar-weak), DBMF (managed futures; starts May 2019), PDBC (commodities; 1099), KMLM (too young), BTAL (not recommended).

## Strategies suggested for pre-registration

1. Defensive trend pair: GLD and IEF, each long above its 200-day average, otherwise BIL, 50/50.
2. Faber 4-sleeve trend: SPY, IEF, GLD and PDBC with the same 200-day rule, 25% each, BIL as the fallback.
3. Managed futures buy and hold: DBMF.
4. Dual momentum (GEM) and a UUP sleeve were left out: the first is equity-correlated and the second overlaps `dollar-weak`.

## Cautions

Correlations are unstable and a hedge can fail when needed. Count every ETF and variant tried as a trial. ETF losses fall under wash-sale rules and gold is taxed at 28%; UUP and DBC are K-1 commodity pools (paper trading ignores tax). Could not verify: Faber and Antonacci headline numbers, several expense ratios, UUP and DBMF tax forms, and that the wash-sale law is unchanged.
