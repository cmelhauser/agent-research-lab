# Developing this agent

`functions.py` has three public practice functions, each with a spec, a correct reference and buggy
variants, and `check.py` runs `tools/write_tests.py` on them with the same validity rules as the grader:

```bash
.venv/bin/python agents/test-writer/dev/check.py
```

The hidden suite uses other functions of the same kind (numeric thresholds in the description,
strings, lists, equal-parameter interactions), so write a general generator, not one tuned to these
three. A spec's `description` often states numbers worth probing on both sides.
