# Pre-registration: re-runs after the 2026-10-26 audit (trial 126)

Written and committed **before** the re-run. The audit (`docs/research/rejected-revisit.md`) found that the Parkinson range estimate behind the `har-vol` overlay was inflated by two Coinbase bad-tick bars (BTC 2017-04-15, ETH 2017-06-21), which made HAR look like a risk reducer when it was only holding less. `moments.parkinson` now clips the log range at 0.4.

* **What is re-run:** `lab research moments` with the clipped estimate. Only `har-vol` changes; the other five variants (EWMA, GARCH, moment overlay, absorption overlay, AR trend) read no range data and must reproduce. This counts as **one new trial (126)**, the corrected `har-vol`.
* **Decision rule:** unchanged from `docs/research/preregistration-moments.md` (replacement and risk-reducer rules, bootstrap and Deflated Sharpe as written there, with the trial count raised by one).
* **Expectation stated in advance:** the reviewer's clipped experiment gave Sharpe 1.77 against the candidate's 1.825, volatility ratio 0.82 and P(Sharpe higher) 0.24, which would fail the risk-reducer rule (volatility at most 0.9x, probability at least 0.4). If the re-run agrees, the "one risk reducer" finding of the moments study is withdrawn and the other conclusions stand.
* **2025+ data:** not read.
