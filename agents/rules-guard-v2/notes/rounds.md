
## Round 1
Hypothesis: the v1 guard lacks the v2 rules (invalid_state, symbol spellings, string-cased sides, numpy/Decimal numbers, sell checks).
Change: rewrote tools/guard.py to follow dev/README.md: validate order (rule 1), sell reads positions only (invalid_state / exceeds_position), buy validates all rules and state first (invalid_state), then halted, daily_guard, floor_room, gross_limit, small_cap_limit with 1e-6 tolerances; holdings summed per base asset; catch-all fails closed.
Checked: dev/check_examples.py all ok; ad hoc Decimal, numpy, mixed-spelling cases; ruff and pylint clean.
Judgement calls: non-str position keys count as unreadable; whitespace-only symbol is invalid_order; floor_model compared exactly.
