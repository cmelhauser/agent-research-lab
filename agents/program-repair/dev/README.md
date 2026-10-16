# Developing this agent

`practice.py` has a few public practice programs (a reference, an input domain and buggy variants) and
`check.py` scores `tools/repair.py` on them the way the grader does:

```bash
.venv/bin/python agents/program-repair/dev/check_repairs.py
```

The hidden suite has other programs with the kinds of slip listed in `spec.yaml`. Think about how many
single edits are possible in a function, which ones the examples can tell apart, and which to prefer
when several fit the examples.
