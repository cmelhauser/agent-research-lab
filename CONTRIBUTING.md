# Contributing

Thanks for helping. This is a research lab: agents are improved by iterating on their files against hidden tests, and the tests are what keep the results honest. Most of the rules below protect that.

## Setup

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
git config core.hooksPath .githooks      # runs every quality gate before each commit
scripts/check.sh                         # ruff, ruff format, pylint 10/10, pytest at 100% line+branch coverage, every definition in lab/ documented
.venv/bin/pytest --no-cov tests/test_x.py  # one file: pass --no-cov, or the 100% coverage gate fails on a partial run
```

Python 3.12 or newer. `scripts/check.sh lint` and `scripts/check.sh test` run the halves. The gate is the same one CI runs, so a green local gate means a green pull request.

## The quality bar

- Every change keeps **pylint at 10.00/10**, **ruff clean and formatted**, and **100% line and branch coverage of `lab/`**.
- Tests never touch the network; fetchers take a client and the tests pass doubles from `tests/fakes.py`.
- Give `parametrize` cases explicit `ids` when the values contain timestamps or object addresses (tests run in parallel).
- Keep docs current: if behaviour, commands or criteria change, update `README.md`, `CLAUDE.md` and `docs/PLAN.md` in the same pull request.

## Rules that keep the results honest

- **Never put eval-suite contents into a prompt for a builder agent**, and don't read the 2025 holdout (`lab/research/split.py`) before a candidate passes `lab backtest accept`.
- **Never delete or rewrite ledger lines or scorecards.** They are the trial count behind the overfitting penalties.
- **Don't hand-edit an agent's `tools/` outside a training run.** Use `/train-agent <name>`; promotion (`lab promote`) is the owner's decision.
- During a training run, don't change the harness (`lab/`, `tests/`, `scripts/`, `.claude/`). If the harness blocks a run, stop it and propose the fix as a separate pull request.
- If a hidden test case is defective, fix it in a separate change, re-lock with a note naming the case, and say so in the pull request.
- New signal sources follow the pre-registered workflow in `lab/research/signal_study.py`: hypotheses first, development data, a rule that picks the leads, commit, then one confirmation on validation.

## Pull requests

Work on a branch and open a pull request into `main`. CI runs lint and tests; the macOS and Python 3.13 jobs run weekly or on demand. Keep each pull request to one change. The template lists what to confirm.

More background: `CLAUDE.md` (architecture and commands) and `docs/PLAN.md` (design and milestones). The idea for the lab comes primarily from bvanhou (see `NOTICE`); the project is MIT-licensed (`LICENSE`). This is research software, not investment advice.
