# Developing this agent

`practice.py` has a few public practice languages and `check_synth.py` scores `tools/synth.py` on them the
way the grader does:

```bash
.venv/bin/python agents/regex-synth/dev/check_synth.py
```

The hidden suite has other languages in the same family (runs of digits or letters, fixed text, a choice of
separator). Think about what the examples cannot show, how long a run can be beyond what was seen, which
character class a run belongs to, and which text is fixed rather than a run.
