# Pre-registration: banking into STRC instead of cash (simulation)

Written and committed before the STRC prices were fetched or any result computed. Date: 2026-10-16. Follows `docs/research/preregistration-banking.md` and `docs/research/cash-and-profit-banking.md`. This is an accounting simulation of what changes if the banked money earns STRC's total return instead of the fed funds rate. It is **not investment advice**, adds **no trials**, and nothing is bought or sold.

## What STRC is

STRC is Strategy Inc's variable-rate perpetual Stretch preferred stock (Nasdaq: STRC), launched in July 2025: $100 stated amount, a cumulative dividend paid when the board declares it (monthly so far), a rate the company resets at its discretion (12% from July 2026), junior to the company's debt, with a parent rated B- by S&P. Research notes from a subagent (not independently verified) are summarised in `docs/research/strc-notes.md`: in a Bitcoin bear phase its price fell about 25% (low close $74.57 on 2026-06-26), its daily return correlation with Bitcoin is about 0.4 (about 0.7 in stress, per press reports), and it is not a cash substitute.

## Data

Daily adjusted closes (total return, with dividends) for STRC from Yahoo Finance's public chart endpoint (`lab data yahoo-daily STRC`), from 2025-07-30. Each daily value is treated as available one day after its date. The sleeve is the shadow candidate's (`btc+eth-ensemble`) daily net returns on the same dates, from the full Coinbase history. These dates are inside the 2025+ window that was already read for the candidate (its holdout is spent), so nothing here can be used to retune it, and nothing here is a test of it.

## Rules (fixed)

Start on STRC's first day with 10,000 USD in the sleeve and an empty bank. At each calendar quarter end, bank a share of the sleeve's gain above its high-water mark exactly as in the banking study (`bank-25` and `bank-50`). The bank earns one of three things, shown side by side: (T) the fed funds rate, (S) STRC's daily total return, or (M) half in each, rebalanced at each banking date. Transaction costs and bid-ask spreads on STRC are ignored, which flatters (S) and (M).

## Reported

For each rule and destination: final total wealth as a multiple of the start, maximum drawdown of total wealth, the final bank balance, and the largest fall of the bank balance's own per-dollar value (for (S), STRC's maximum drawdown over the window). A stress row shows what a repeat of STRC's observed 25% fall would do to the bank balance at its largest.

## What this cannot show

Fifteen months, one Bitcoin cycle phase, and a security with a short history. The June 2026 drawdown is the main event and a different path could look better or far worse. STRC's 12% yield is compensation for credit and Bitcoin-linked price risk, so the destinations are not comparable on return alone; the point of banking was protection, and STRC does not provide it. Taxes (STRC's distributions have been reported as return of capital) and the availability of STRC on Coinbase are not modelled or verified.
