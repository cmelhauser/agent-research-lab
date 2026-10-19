"""Runs one agent's evals/run.py in a separate interpreter.

Invoked by lab.evals as `python -I _eval_worker.py <agent_dir> <result_path>`.
Stdlib only, so it doesn't depend on the lab package being importable. The
result goes to a file, not stdout, so eval code may print freely.
"""

import importlib.util
import json
import sys
import traceback
from pathlib import Path


def main() -> int:
    """Evaluate the agent named in argv and write the result JSON."""
    agent_dir, result_path = Path(sys.argv[1]), Path(sys.argv[2])
    try:
        path = agent_dir / "evals" / "run.py"
        spec = importlib.util.spec_from_file_location(f"evals_{agent_dir.name}", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        metrics = module.evaluate(agent_dir)
        # Serialising here, inside the try, so a metric that is not JSON (a numpy integer, a set) is
        # reported as an eval failure with its traceback instead of killing the worker.
        result_path.write_text(json.dumps({"ok": True, "metrics": metrics}), encoding="utf-8")
    except Exception:  # pylint: disable=broad-exception-caught  # any failure is reported, not raised
        result = {"ok": False, "error": traceback.format_exc()}
        result_path.write_text(json.dumps(result), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
