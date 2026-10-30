# Mutation testing of the money path

Written 2026-10-22 (item 1 of `docs/PLAN-improvements.md`). Coverage says which lines ran; it does not say whether the answer was checked. Mutation testing plants a small deliberate bug (flip `<` to `<=`, swap `+=` for `=`, replace `continue` with `break`, blank a string) in a copy of the code and runs the tests; a mutant that survives is a bug the suite would not have caught.

## How to run it

```bash
.venv/bin/pip install -e '.[dev,mutation]'
scripts/mutation.sh                       # every mutant, about ten minutes on six cores
scripts/mutation.sh "lab.paper.pilot.*"   # only mutants whose name matches
```

Scope (`[tool.mutmut]` in `pyproject.toml`): `lab/execution/` (executor, Binance.US adapter, broker) and `lab/paper/pilot.py` (fill log, equity and value index, order sheet, stop rules, report text), tested by `tests/test_execution*.py`, `test_binance_us.py`, `test_paper_pilot.py` and the three `test_money_path_*.py` files written for this. It is on demand and before any capital step, not in the pre-commit hook. `mutants/` is a scratch copy and is gitignored.

The script fails if a surviving mutant is not in `docs/research/mutation-equivalents.txt`, the list of survivors that were read one by one and judged equivalent (they change nothing any input can show).

## Result

| | mutants | killed | survived | timed out |
|---|---|---|---|---|
| first run, before the new tests | 2,199 | 1,841 | 357 | 1 |
| after `tests/test_money_path_*.py` | 2,204 | 2,157 | 46 | 1 |
| after the SOL satellite (2026-10-22), with `tests/test_sol_sleeve.py` | about 2,240 | all but 48 | 48 | 1 |

The 46 survivors are all reviewed: time-zone names in another case, file names in another case (the Mac file system ignores case), urllib's handling of `method=None`, `'F'` against `'f'` for a finite Decimal, comparisons that differ only at an exactly equal float, and ids that cannot repeat inside one run.

## What it found

* **A real boundary defect.** A drawdown of exactly 20% computes as `0.19999999999999996`, so `drawdown >= 0.20` was false and the stop rule did not fire at the documented limit (the same for the 10% review level). The thresholds in `pilot.alerts_of` and `pilot.guard_state` now carry the existing `EPS` of 1e-9. No data reached this exactly, but the flatten is the rule the whole pilot rests on.
* **Assertions that held for the wrong answer.** The daily-total accounting in `place_all` had no test in which an earlier run's buy, a sell, a rejection or a dry run had to be excluded (or included); `spent = x` for `spent += x` survived. `sync_fills` was never given a fill from before the deposit by an exchange that ignores the start time (the test broker filtered it first). The order sheet's minimum, band and flatten floors were never tested at exactly the limit. The tracking window's length, its start and its end, and where a cash flow blocks the comparison, were untested. The report and order-sheet text had no exact-output test.
* **Weak adapter checks.** Each Binance.US request was checked for what it returned but not for its method, path, whether it was signed, or the order of the signed fields; the minimum-size boundaries, the rejection messages, and the sum of orders cancelled over two pairs were not pinned down.

## What it does not tell you

A killed mutant shows the suite notices that change, not that the code is right: the tests were written by the same author as the code, so an assumption shared by both survives. It complements the independent reviews and the property tests in the plan; it does not replace them. `lab/backtest/metrics.py` was added on 2026-10-23: 28 survivors cut to 8 reviewed (`tests/test_metrics_boundaries.py`, expected values computed independently with numpy and scipy). The prop simulator's **core** (`sizer_scale`, `step`, `reached_target`, `guard_fill`, `day_result`, `row_min`, `realised_sigma`, `first_true`, `simulate`, `run_phase`, `run_evaluation`, `take_payouts`) was added the same day with `tests/test_prop_boundaries.py` (hand-built few-day paths whose outcome follows from the rule by arithmetic): a first run left about 60 survivors in those functions, now 13 reviewed equivalents. **The rest of `prop.py` was reviewed on 2026-10-29** (`tests/test_prop_summaries.py`: 25 tests whose expected values follow from the rule by arithmetic, for `score_rules`, `summarise`, `quantile`, `windows`, `family`, `hourly_matrix`, `daily_funding`, `basket`, `coin_held`, `strategy_paths`, `best_by_size`, `factor_rows`, `adopted`, `layer_rows`, `cost_sections`, the `Paths` methods and the two reports' structure): 261 survivors cut to 115, of which 45 are reasoned equivalents (guards that cannot fire, NaN from an empty mean, unused arguments; each with its reason in the list) and 70 are string-only edits to report wording, classified by stripping string literals from both sides of the diff. The first whole run then surfaced 32 unreviewed survivors in `lab/execution/alpaca.py` (the stock adapter, added after the previous whole run): `submit`'s success path, the crypto `gtc` time-in-force and a missing account number were untested; three tests in `tests/test_alpaca.py` kill 30 and the two `call(None, ...)` mutants are equivalent (urllib posts whenever a body is attached). `scripts/mutation.sh` now runs whole. Two lessons: mutmut caches its configuration and the copied tests in `mutants/`, so after adding a test file to `pytest_add_cli_args_test_selection` run `rm -rf mutants` or the new tests are not used; and the `Paths` method mutants are named `xǁPathsǁ…`, which a pattern on `x_` misses. Run the reviewed core with `scripts/mutation.sh 'lab.research.prop.x_sizer_scale__*' 'lab.research.prop.x_step__*' ...` (one pattern per function); a full `scripts/mutation.sh` will list the unreviewed ones as failures until they are killed or reviewed. Note: after `rm -rf mutants` the first full run can report survivors that a second run over just those names kills, so re-run the survivors before reviewing them.
