# rules-guard rounds

Baseline: only the invalid-order and halted checks (tools/guard.py).

## Round 1
Hypothesis: the baseline lacks rules 2 and 4-7; implementing them exactly as dev/README.md, in order, closes the gap.
Change: tools/guard.py now does all eight rules with the 1e-6 tolerances; sells are checked right after validity and
only blocked by exceeds_position; unreadable rules/state on a buy fail closed (blocked, reason "halted"); non-finite
or bool numbers are invalid; unknown floor_model uses the stricter of the two floors.
Checked: dev/check_examples.py (8 original + 16 boundary cases) all ok; ruff and pylint clean.
