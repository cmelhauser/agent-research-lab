"""Reference solution for program-repair: proves the suite is solvable. Builders can't read tests/."""

import ast
import copy
import signal

COMPARES = [ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq]
ARITH = [ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod]


class SlowError(Exception):
    """A call took too long."""


def alarm(_signum, _frame):
    raise SlowError


def run(source: str, args: dict):
    """('ok', value) or ('error', None) for one example call."""
    namespace: dict = {}
    previous = signal.signal(signal.SIGALRM, alarm)
    signal.setitimer(signal.ITIMER_REAL, 0.5)
    try:
        exec(compile(source, "<c>", "exec"), namespace)  # pylint: disable=exec-used
        return "ok", namespace["f"](**copy.deepcopy(args))
    except BaseException:  # pylint: disable=broad-exception-caught
        return "error", None
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def agrees(source: str, examples: list[dict]) -> bool:
    """Whether the program reproduces every example."""
    for e in examples:
        status, value = run(source, e["args"])
        if status != "ok" or type(value) is not type(e["expected"]) or value != e["expected"]:
            return False
    return True


def edits(tree: ast.AST):
    """Every single-edit variant of the tree, as (unparsed source) strings in source order."""
    nodes = [n for n in ast.walk(tree) if hasattr(n, "lineno")]
    for index, node in enumerate(nodes):
        for replacement in alternatives(node):
            clone = copy.deepcopy(tree)
            target = [n for n in ast.walk(clone) if hasattr(n, "lineno")][index]
            apply(target, replacement)
            yield ast.unparse(ast.fix_missing_locations(clone))


def alternatives(node: ast.AST) -> list:
    """Plausible one-step changes to a node, as (field, value) pairs or ('node', node) replacements."""
    out: list = []
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        out += [("ops", [c()]) for c in COMPARES if not isinstance(node.ops[0], c)]
    elif isinstance(node, (ast.BinOp, ast.AugAssign)):
        out += [("op", c()) for c in ARITH if not isinstance(node.op, c)]
        if isinstance(node, ast.BinOp):
            out += [("node", node.left), ("node", node.right)]
    elif isinstance(node, ast.BoolOp):
        out.append(("op", ast.Or() if isinstance(node.op, ast.And) else ast.And()))
    elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
        out.append(("value", not node.value))
    elif isinstance(node, ast.Constant) and isinstance(node.value, int):
        around = [node.value + 1, node.value - 1, 0, 1, -node.value, node.value * 10]
        around += [node.value // 10] if abs(node.value) >= 10 else []
        out += [("value", v) for v in dict.fromkeys(around) if v != node.value]
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        out.append(("node", node.operand))
    elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in ("min", "max"):
        out.append(("id", "max" if node.id == "min" else "min"))
    elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
        out += [
            ("node", ast.BinOp(copy.deepcopy(node), op, ast.Constant(1))) for op in (ast.Add(), ast.Sub())
        ]
    return out


def apply(target: ast.AST, replacement) -> None:
    """Make one change in place."""
    field, value = replacement
    if field == "node":
        replacement_node = copy.deepcopy(value)
        for attr in ("lineno", "col_offset", "end_lineno", "end_col_offset"):
            setattr(replacement_node, attr, getattr(target, attr))
        target.__class__ = replacement_node.__class__
        target.__dict__.clear()
        target.__dict__.update(replacement_node.__dict__)
    else:
        setattr(target, field, value)


def repair(source: str, examples: list[dict]) -> str:
    """The original if it already matches the examples, else the first single edit that does."""
    if agrees(source, examples):
        return source
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source
    for candidate in edits(tree):
        if agrees(candidate, examples):
            return candidate
    return source
