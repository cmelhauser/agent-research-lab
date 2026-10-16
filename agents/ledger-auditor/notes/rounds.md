# Rounds

## Round 1
Hypothesis: baseline implements 2 of ~15 rules; implementing every spec rule generally closes the gap.
Change: rewrote tools/audit_ledger.py (parse/skip, stable sort by ts, replayed state machine for status,
promotion, trials, reviews, train runs, holdout). Added dev/check_examples.py.
Checked: 4 public examples pass; an edge ledger gives the expected multi-code result; ruff/pylint clean.
Ambiguity choices: promotion needs latest eval passed is True and a pass review before it with matching trial;
bool trial values never count as ints; non-string ts is compared via its JSON text.
