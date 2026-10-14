
## Round 1
Hypothesis: baseline implements only 2 of the 10 codes. Change: full rewrite of tools/check_dataset.py
(regex ISO 8601 parser: extended/basic, date-only, T/t/space, fractions, Z/z/offsets; UTC marker = Z or zero offset;
all codes; time checks skipped for a column that fails to parse; short rows padded with empty cells).
Checked: dev/examples.json and dev/edge_cases.py pass; ruff and pylint clean.
Open ambiguities: date-only counts as not_utc; -00:00 counted as UTC; reduced forms (YYYY-MM) unparseable.
