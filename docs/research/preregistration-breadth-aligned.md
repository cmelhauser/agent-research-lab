# Pre-registration: the altcoin `breadth` agent with its flag aligned to the trend signal (trial 161)

Written and committed 2026-10-27 **before** the aligned variant was run. The audit (`rejected-revisit.md`) found that `breadth` (`lab/research/altcoins.py`) is one day staler than the trend rule it filters. The trend rule's position on day *t* uses the close of *t* and is filled at the next open. The breadth flag was published with `available_at` one day after the bar's start, so `known_indicator` gave day *t* the flag from the close of *t* - 1. The audit's quick check lifted its Sharpe from 0.98 to 1.04 (candidate 1.13), but that was a look at results, not a test.

## The variant (fixed now)

Identical to `breadth` in every respect (the candidate held while at least two of BTC, ETH, XRP and SOL closed above their own 100-day average; 10 bps a side; 2021-01-01 to 2024-12-31; pre-2025 data only) except that the flag from the close of day *t* is available to day *t*'s position, the same alignment as the trend signal. This is causal in the lab's sense: the position of row *t* uses closes up to *t*, and a test checks truncation invariance. One trial: **161**.

## Decision (fixed now)

The replacement rule and the risk-reducer rule of the altcoin study (`lab/research/moments.py`), against the candidate on the same dates, with the same trial count as that study plus this trial (**70**): replacement needs P(Sharpe higher) at least 0.80, drawdown no larger and Deflated Sharpe at least 0.75; the risk reducer needs volatility at most the rule's ratio with the other conditions. The unaligned `breadth` is reported next to it for reference. A qualifier would need its own one-shot holdout (rule v2), but 2025+ is spent for the altcoin agents, so a qualifier could only be followed forward like `four-coin`.

## What this cannot show

Four years of data; a fixed alignment cannot turn a weak filter into a good one. The expected outcome is a Sharpe a little below the candidate's and no qualification.
