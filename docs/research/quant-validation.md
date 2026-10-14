# Quant validation and harness practices

Research notes (2026-10-11) for milestones M3 (data) and M6 (backtest and acceptance criteria). **Check the formulas against the papers before implementing.** They were reproduced from memory of the papers, not re-fetched.

## Python version

On PyPI today, every planned dependency has Python 3.14 wheels for macOS arm64 and Linux except **hmmlearn**. Its wheels stop at 3.13 and it hasn't had a release since 2024.

- CI tests 3.12–3.14.
- **Decision (M5):** no hidden Markov model and no hmmlearn dependency. Regimes come from a causal GARCH volatility forecast (`lab/research/regime.py`), so the lab stays on current Python.
- vectorbt requires Python <3.15.

## Formulas

All Sharpe ratios are per period (not annualized). T is the number of observations, γ₃ is skew, and γ₄ is **raw** kurtosis (3 for a normal distribution, not excess kurtosis).

| Formula | What it measures | Definition |
|---|---|---|
| **PSR(SR\*)** | Probability that the true Sharpe exceeds SR\* | Φ( (SR̂ − SR\*)·√(T−1) / √(1 − γ₃·SR̂ + ((γ₄−1)/4)·SR̂²) ) |
| **Deflated Sharpe Ratio** | PSR, measured against the best Sharpe that N trials would produce by chance | PSR(SR₀), where SR₀ = √V[SR̂ₙ] · ((1−γ)·Φ⁻¹(1−1/N) + γ·Φ⁻¹(1−1/(N·e))), γ = 0.5772156649 |
| **MinTRL** | Minimum track record length needed for confidence 1−α | 1 + (1 − γ₃·SR̂ + ((γ₄−1)/4)·SR̂²)·(Z₁₋α/(SR̂ − SR\*))². Defined only when SR̂ > SR\*. |

For the Deflated Sharpe Ratio, N and V[SR̂ₙ] come from the ledger, which logs every trial. Correlated trials should be clustered so that N counts only independent ones.

### Probability of Backtest Overfitting (PBO), via combinatorially symmetric cross-validation (CSCV)

1. Build a T×N matrix of returns: one column per configuration tried.
2. Split the rows into S contiguous blocks, where S is even (16 is typical; each block needs about 20–60 or more observations).
3. For each of the C(S, S/2) ways to pick half the blocks: the chosen half is in-sample, the rest is out-of-sample.
4. Find the configuration with the best in-sample result, n\*.
5. Compute its out-of-sample rank as a fraction, ω̄ = rank / (N+1), and λ = ln(ω̄/(1−ω̄)).
6. **PBO = the share of splits where λ ≤ 0.**

### Cross-validation for time series

- **Purged k-fold with embargo:**
  - Each label covers a time span [t0, t1].
  - Remove any training sample whose span overlaps a test sample's span.
  - Also drop training samples in an embargo window just after each test fold, about 1% of T.
  - Never shuffle.
- **Combinatorial purged CV:** split into N groups and use k of them for testing. That gives C(N, k) splits and C(N−1, k−1) separate backtest paths, so the result is a distribution of Sharpe ratios rather than a single number.

## Libraries

**Write these in-house** (about 150 lines with numpy and scipy):

- **pypbo:** AGPL licence, stale.
- **mlfinlab:** now proprietary.
- **timeseriescv:** abandoned.
- **skfolio** (BSD licence, maintained) has `CombinatorialPurgedCV` but no Deflated Sharpe or PBO. Use it only to cross-check our split counts in tests.

## Harness practices

- **Isolate trials.** Anthropic found agents exploiting leftover state such as git history. Give each trial a fresh worktree or temporary directory, a timeout and resource limits. Docker or a VM is stronger.
- **Expect reward hacking.** METR saw agents editing tests, reading reference answers and monkey-patching scorers. Defenses:
  - Run the evaluator as a separate process the agent can't write to.
  - Hash-lock the eval suite and data snapshots.
  - Treat implausibly high scores as alarms.
  - Read transcripts.
- **Grade outcomes, not paths.** Prefer deterministic graders. Keep a reference solution so every task is provably solvable. A 0% pass rate usually means a broken task or grader.
- **Make runs reproducible.** Seed all randomness. Record a content hash of each data snapshot, the git SHA and the lockfile.

## Look-ahead guardrails (M3)

- **Two timestamps on every feature:** `event_time` (the period the value describes) and `available_at` (when it was published, plus a safety lag).
  - Join only on `available_at`, using an as-of join that looks backward (`join_asof` in polars, `merge_asof` in pandas).
  - Set `allow_exact_matches=False` when a value released at time t can't be traded at time t.
- **Use vintages.** For macro data, use ALFRED's as-published values, not the latest revised figures.
- **Required tests:**
  - `available_at < decision_time` for every row.
  - Truncation invariance: features computed on data cut off at time t must equal the full-history features at t.
  - A future-corruption canary: corrupting future rows must not change past signals.
  - No centered rolling windows.
  - Purge labels whose horizon crosses a train/test boundary.
  - Compare against a random-signal baseline.

## Sources

SSRN 2460551 (Deflated Sharpe Ratio), 1821643 (MinTRL), 2326253 (PBO); López de Prado, *Advances in Financial Machine Learning*, chs. 7 and 12; anthropic.com/engineering/demystifying-evals-for-ai-agents; metr.org/blog/2025-06-05-recent-reward-hacking; inspect.aisi.org.uk/sandboxing.html; docs.pola.rs `join_asof`; pypi.org JSON API.
