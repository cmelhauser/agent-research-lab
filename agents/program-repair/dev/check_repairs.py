"""Score tools/repair.py on the public practice programs (run from the repo root).

    .venv/bin/python agents/program-repair/dev/check_repairs.py

It builds examples and hidden tests the way the grader does (examples include inputs where the buggy
program is wrong; the tests include all such inputs) and reports whether the repaired program matches the
reference. The hidden programs are different and more numerous.
"""

import copy
import importlib.util
import random
from pathlib import Path

HERE = Path(__file__).parent


def load(path: Path, name: str):
    """Import a module from a file path."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sample(param: dict, rng: random.Random):
    """A random in-domain value."""
    if param["type"] == "int":
        return rng.randint(param["min"], param["max"])
    length = rng.randint(param["min_len"], param["max_len"])
    return [rng.randint(param["min"], param["max"]) for _ in range(length)]


def run(source: str, args: dict):
    """The result of f(**args) in `source`, or the exception name."""
    namespace: dict = {}
    exec(source, namespace)  # pylint: disable=exec-used
    try:
        return namespace["f"](**copy.deepcopy(args))
    except Exception as e:  # pylint: disable=broad-exception-caught
        return type(e).__name__


def main() -> None:
    """Report, for every practice variant, whether the repaired source matches the reference."""
    repair = load(HERE.parent / "tools" / "repair.py", "tool").repair
    for program in load(HERE / "practice.py", "practice").PRACTICE:
        for kind, source in [*[("buggy", b) for b in program["bugs"]], ("correct", program["ref"])]:
            rng = random.Random(program["name"] + kind)
            pool = [{p["name"]: sample(p, rng) for p in program["params"]} for _ in range(300)]
            wrong = [c for c in pool if run(source, c) != run(program["ref"], c)]
            shown = [*wrong[:2], *pool][:8]
            examples = [{"args": c, "expected": run(program["ref"], c)} for c in shown]
            fixed = repair(source, copy.deepcopy(examples))
            ok = all(run(fixed, c) == run(program["ref"], c) for c in pool)
            print(f"{program['name']} ({kind}): {'ok' if ok else 'WRONG'}")


if __name__ == "__main__":
    main()
