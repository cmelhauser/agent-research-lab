# Developing this agent

`examples.json` holds a few public examples with the expected finding codes. Real ledgers to study
are in `agents/*/ledger.jsonl`; the code that replays them is `lab/ledger.py`. The hidden suite covers
many more ledgers and injected faults, so implement every rule in `spec.yaml` generally and write your
own edge cases.

Run the tool from the repo root, importing it by path:

```python
import importlib.util

spec = importlib.util.spec_from_file_location("tool", "agents/ledger-auditor/tools/audit_ledger.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
print(tool.audit_ledger(open("agents/hello-agent/ledger.jsonl").read()))
```
