"""Run the public examples plus an edge case with the audit tool."""

import importlib.util
import json
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("tool", "agents/ledger-auditor/tools/audit_ledger.py")
tool = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tool)

EXAMPLES = json.loads(Path("agents/ledger-auditor/dev/examples.json").read_text(encoding="utf-8"))
for example in EXAMPLES:
    print(tool.audit_ledger(example["ledger"]) == example["expected"])

EDGE = "\n".join(
    [
        "x",
        "[1]",
        '{"ts":"b","type":"holdout"}',
        '{"ts":"a","type":"status","status":"promoted"}',
        '{"ts":"c","type":"foo"}',
        '{"ts":"d"}',
        '{"ts":"e","type":"holdout"}',
    ]
)
print(tool.audit_ledger(EDGE))
