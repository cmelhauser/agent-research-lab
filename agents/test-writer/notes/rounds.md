# Rounds

## Round 1
Hypothesis: baseline (3 all-min/max/mid cases) misses thresholds, interactions, duplicates.
Change: rewrote tools/write_tests.py. Per-type candidate values (domain edges, description numbers +/- steps,
alphabet chars, list shapes), sampled whole cases filtered by constraints, greedy feature-coverage selection
(special values, param relations <,=,>, pairs, string/list shape). Added dev/extra_check.py (validity smoke).
Checked: dev/check.py kills all practice mutants, 40/40 valid; extra_check 40/40 valid; ruff and pylint clean.
