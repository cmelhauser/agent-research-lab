# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Purpose

A testbed for training agents by iteration: improving their prompts, skills, tools and configs against fixed acceptance criteria. No model weights are trained. The first real agent will be an ICT-strategy Bitcoin trading bot. Design and milestones are in `docs/PLAN.md`. Research notes that later milestones depend on are in `docs/research/` (Claude Code orchestration, data sources, quant validation formulas). Read the relevant note before building M2, M3 or M6.

## Commands

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'   # setup
git config core.hooksPath .githooks                          # enable the pre-commit gate
scripts/check.sh                                             # every gate: ruff, ruff format, pylint 10/10, pytest at 100% coverage
.venv/bin/pytest tests/test_cli.py::test_promote_guards      # single test (coverage gate applies to full runs)
.venv/bin/pytest --no-cov -k ledger                          # subset without the coverage gate
.venv/bin/ruff format .                                      # auto-format
.venv/bin/lab list | lock-evals <a> | eval <a> | status <a> | clone <src> <new> | promote <a> --note "..."
```

The quality bar is enforced, not aspirational. `scripts/check.sh` runs in the pre-commit hook and in CI (`.github/workflows/ci.yml`: Ubuntu and macOS × Python 3.12–3.14), and fails on any ruff finding, unformatted file, pylint score below 10, or less than 100% line+branch coverage of `lab/`. Code that can only run as a subprocess entry point is excluded from coverage via `exclude_also` in `pyproject.toml`. Test its body in-process instead (see `test_worker_in_process`).

## Architecture

- **Agent package:** `agents/<name>/` contains:
  - `spec.yaml`: goal, `acceptance` criteria, `budget`, `eval_timeout_s`. Strictly validated; unknown keys are errors.
  - `tools/`
  - `evals/run.py`: defines `evaluate(agent_dir) -> dict[str, float]`.
  - `runs/`: one scorecard JSON per eval.
  - `ledger.jsonl`
- **The ledger is the source of truth** (`lab/ledger.py`). It's an append-only JSONL file, committed to git and merged with `merge=union` (`.gitattributes`). Agent state (status, parent, eval lock, trials) is rebuilt by replaying it sorted by `ts`. It lives in git rather than a local database so Mac and cloud-session runs all count toward one trial total.
- **Never delete or rewrite ledger lines or scorecards.** `trial_count` is the trial count N for the Deflated Sharpe / Probability of Backtest Overfitting penalties.
- **Eval integrity** (`lab/integrity.py`): `lab lock-evals` records a SHA-256 of `evals/` in the ledger. `lab eval` refuses to score if `evals/` no longer matches. Re-locking after trials prints a warning and is recorded.
- **Eval isolation** (`lab/evals.py`): `evals/run.py` runs via `lab/_eval_worker.py` in a separate `python -I` process with a timeout. Results come back through a temporary file, so eval code may print. Metrics must be finite numbers.
- **Lifecycle:** `draft → training → candidate → promoted → deployed` (+ `retired`), enforced by `TRANSITIONS`.
  - A passing eval moves a draft or training agent to `candidate`.
  - `promote` requires all of: the latest eval passed, it ran on committed code (`git_sha` without `-dirty`; the agent's own `runs/` and ledger are ignored when checking), it ran under the current eval lock, and a `--note`.
- **Budgets** (`lab/budget.py`): spec values can only tighten `PLAN_LIMITS[LAB_PLAN]`, never loosen them. The default plan is `pro`: at most 5 parallel agents, 8 rounds, plateau patience of 2.
- **CLI exit codes:** 0 ok/passed, 1 eval ran but didn't pass, 2 error (`LabError`).
- Ledger records carry `actor` (`LAB_ACTOR`, e.g. `evaluator`) and `env` (`local` or `cloud`, detected from `CLAUDE_CODE_REMOTE`, overridable with `LAB_ENV`). Hostnames aren't recorded.

## Rules for training work

- Builders must not edit an agent's `evals/` or `ledger.jsonl`, or run `lab lock-evals`. Only the evaluator role does. M2 will enforce this with a `PreToolUse` hook keyed on `agent_type` (see `docs/research/claude-code-orchestration.md`). Locked holdout data is never read during training.
- `agents/hello-agent` is a deliberately incomplete toy (scores 0.6) used to test the training loop. Don't fix it by hand. The tests use `tests/fixtures/fixed_words_to_number.py` to simulate a builder.
- Exchanges: Coinbase is #1 (live data, paper and live trading). Binance is #2: its `data.binance.vision` archive and the Binance.US spot API only. Binance.com and Bybit APIs are geo-blocked from the US.
