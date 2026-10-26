"""Every module, class and function in `lab/` carries a docstring (the "fully commented" rule)."""

import ast
from pathlib import Path

LAB = Path(__file__).resolve().parent.parent / "lab"


def undocumented() -> list[str]:
    """`file:line name` for each module, class or function (nested ones included) without a docstring."""
    missing = []
    for path in sorted(LAB.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        if not ast.get_docstring(tree):
            missing.append(f"{path.relative_to(LAB.parent)}: module")
        for node in ast.walk(tree):
            kinds = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
            if isinstance(node, kinds) and not ast.get_docstring(node):
                missing.append(f"{path.relative_to(LAB.parent)}:{node.lineno} {node.name}")
    return missing


def test_every_definition_in_lab_is_documented():
    """A new function without a docstring fails here, listing where it is."""
    assert not undocumented()
