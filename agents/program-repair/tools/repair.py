"""Single-edit program repair.

Enumerate every single-edit mutant of the function (operators, constants, +1 / unary minus, True/False,
min/max, loop bounds, a wrong variable), keep the ones that reproduce all examples, and choose the most
natural by a fixed cost table, using crash behaviour on perturbed inputs to break ties. A program that
already satisfies the examples is returned unchanged.
"""

import ast
import copy
import math
import signal
import time

CALL_LIMIT_S = 0.15
TOTAL_LIMIT_S = 8.0


class _Timeout(BaseException):
    """Raised by the alarm handler (BaseException so program code cannot swallow it)."""


def _on_alarm(signum, frame):
    del signum, frame
    raise _Timeout


def _guarded(func, *args, **kwargs):
    """Run func under a wall-clock limit. Returns ('ok', value), ('error', name) or ('timeout', None)."""
    try:
        old = signal.signal(signal.SIGALRM, _on_alarm)
    except ValueError:  # not the main thread: run without an alarm
        old = None
    try:
        if old is not None:
            signal.setitimer(signal.ITIMER_REAL, CALL_LIMIT_S)
        return ("ok", func(*args, **kwargs))
    except _Timeout:
        return ("timeout", None)
    except Exception as exc:  # pylint: disable=broad-exception-caught
        return ("error", type(exc).__name__)
    finally:
        if old is not None:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old)


def _define(code):
    namespace: dict = {}
    exec(code, namespace)  # pylint: disable=exec-used
    return namespace["f"]


def _load(tree):
    """Compile an AST and return the function f, or None."""
    try:
        code = compile(tree, "<repair>", "exec")
    except (SyntaxError, ValueError, RecursionError, TypeError):
        return None
    status, func = _guarded(_define, code)
    return func if status == "ok" and callable(func) else None


def _same(got, want):
    if isinstance(got, bool) != isinstance(want, bool):
        return False
    if isinstance(got, float) and isinstance(want, float):
        if math.isnan(got) and math.isnan(want):
            return True
        return math.isclose(got, want, rel_tol=1e-9, abs_tol=1e-12)
    try:
        return bool(got == want)
    except Exception:  # pylint: disable=broad-exception-caught
        return False


def _passes(func, example):
    status, value = _guarded(lambda: func(**copy.deepcopy(example["args"])))
    return status == "ok" and _same(value, example["expected"])


def _score(func, examples):
    """(number of examples reproduced, whether all are)."""
    count = 0
    for example in examples:
        if _passes(func, example):
            count += 1
    return count


def _all_pass(func, examples):
    return all(_passes(func, example) for example in examples)


# ---------------------------------------------------------------- mutation tables

_CMP_COST = {
    (ast.Lt, ast.LtE): 1.0,
    (ast.Gt, ast.GtE): 1.0,
    (ast.Eq, ast.NotEq): 1.0,
    (ast.Is, ast.IsNot): 1.0,
    (ast.In, ast.NotIn): 1.0,
    (ast.Lt, ast.Gt): 1.5,
    (ast.LtE, ast.GtE): 1.5,
    (ast.Lt, ast.GtE): 2.0,
    (ast.Gt, ast.LtE): 2.0,
    (ast.Eq, ast.Lt): 2.5,
    (ast.Eq, ast.Gt): 2.5,
    (ast.Eq, ast.LtE): 2.5,
    (ast.Eq, ast.GtE): 2.5,
    (ast.NotEq, ast.Lt): 2.5,
    (ast.NotEq, ast.Gt): 2.5,
    (ast.NotEq, ast.LtE): 2.5,
    (ast.NotEq, ast.GtE): 2.5,
}
_ARITH_COST = {
    (ast.Add, ast.Sub): 1.0,
    (ast.Add, ast.Mult): 1.0,
    (ast.Div, ast.FloorDiv): 1.0,
    (ast.Mult, ast.FloorDiv): 1.8,
    (ast.Mult, ast.Div): 1.8,
    (ast.Sub, ast.Mult): 1.8,
    (ast.Mod, ast.FloorDiv): 1.8,
    (ast.Mod, ast.Mult): 2.0,
    (ast.Add, ast.Mod): 2.0,
    (ast.Sub, ast.Mod): 2.0,
    (ast.Add, ast.FloorDiv): 2.5,
    (ast.Add, ast.Div): 2.5,
    (ast.Sub, ast.FloorDiv): 2.5,
    (ast.Sub, ast.Div): 2.5,
    (ast.Mod, ast.Div): 2.5,
    (ast.Pow, ast.Mult): 2.0,
}
_NAME_SWAPS = {"min": "max", "max": "min", "any": "all", "all": "any"}


def _pairs(table):
    """Symmetric lookup {type: [(other_type, cost)]}."""
    out: dict = {}
    for (left, right), cost in table.items():
        out.setdefault(left, []).append((right, cost))
        out.setdefault(right, []).append((left, cost))
    return out


_CMP_ALTS = _pairs(_CMP_COST)
_ARITH_ALTS = _pairs(_ARITH_COST)


def _int_alternatives(value):
    """(new value, cost) for an int constant."""
    out = {value + 1: 1.0, value - 1: 1.0}
    candidates = (
        (0, 2.0),
        (1, 2.0),
        (-value, 2.0),
        (value * 10, 2.2),
        (value + 2, 2.5),
        (value - 2, 2.5),
    )
    for new, cost in candidates:
        out.setdefault(new, cost)
    if value % 10 == 0 and value:
        out.setdefault(value // 10, 2.2)
    out.setdefault(2, 3.0)
    out.setdefault(value * 2, 3.0)
    out.pop(value, None)
    return list(out.items())


def _float_alternatives(value):
    out = {value + 1: 1.5, value - 1: 1.5, 0.0: 2.5, 1.0: 2.5, -value: 2.5, value * 10: 2.5}
    out.pop(value, None)
    return list(out.items())


def _const(value):
    return ast.Constant(value=value)


def _is_plain_number(node, value=None):
    ok = (
        isinstance(node, ast.Constant)
        and isinstance(node.value, (int, float))
        and not isinstance(node.value, bool)
    )
    return ok and (value is None or node.value == value)


def _wrappable(child, parent, field):
    if field == "func" or isinstance(parent, (ast.Delete,)):
        return False
    if not isinstance(child, (ast.Name, ast.Subscript, ast.Call, ast.BinOp, ast.Attribute)):
        return False
    return isinstance(getattr(child, "ctx", ast.Load()), ast.Load)


# ---------------------------------------------------------------- edit enumeration
# An edit is (cost, apply) where apply(parent) mutates the matching node of a deep copy.


def _swap_operands(node):
    node.left, node.right = node.right, node.left


def _node_edits(node):
    """Edits that change an operator or name in place on `node`."""
    edits = []
    if isinstance(node, ast.Compare):
        for index, op in enumerate(node.ops):
            for alt, cost in _CMP_ALTS.get(type(op), []):
                edits.append((cost, lambda n, i=index, a=alt: n.ops.__setitem__(i, a())))
    if isinstance(node, (ast.BinOp, ast.AugAssign)):
        for alt, cost in _ARITH_ALTS.get(type(node.op), []):
            edits.append((cost, lambda n, a=alt: setattr(n, "op", a())))
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Sub, ast.Div, ast.FloorDiv, ast.Mod)):
        edits.append((2.5, _swap_operands))
    if isinstance(node, ast.BoolOp):
        alt = ast.Or if isinstance(node.op, ast.And) else ast.And
        edits.append((1.0, lambda n, a=alt: setattr(n, "op", a())))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _NAME_SWAPS:
        edits.append((1.0, lambda n: setattr(n.func, "id", _NAME_SWAPS[n.func.id])))
    return edits


def _constant_edits(child):
    value = child.value
    if isinstance(value, bool):
        return [(1.0, lambda: _const(not value))]
    if isinstance(value, int):
        return [(cost, lambda v=new: _const(v)) for new, cost in _int_alternatives(value)]
    if isinstance(value, float):
        return [(cost, lambda v=new: _const(v)) for new, cost in _float_alternatives(value)]
    return []


def _replacement_edits(child, parent, field, names):
    """Edits producing a replacement expression for `child`: list of (cost, make(child) -> expr)."""
    out = []
    if isinstance(child, ast.Constant):
        out += [(cost, lambda c, make=make: make()) for cost, make in _constant_edits(child)]
    if isinstance(child, ast.UnaryOp) and isinstance(child.op, (ast.Not, ast.USub)):
        out.append((1.5 if isinstance(child.op, ast.Not) else 1.0, lambda c: c.operand))
    if isinstance(child, ast.BinOp) and isinstance(child.op, (ast.Add, ast.Sub)):
        if _is_plain_number(child.right, 1):
            out.append((1.0, lambda c: c.left))
        if isinstance(child.op, ast.Add) and _is_plain_number(child.left, 1):
            out.append((1.0, lambda c: c.right))
    if _wrappable(child, parent, field):
        out.append((1.5, lambda c: ast.BinOp(left=c, op=ast.Add(), right=_const(1))))
        out.append((1.5, lambda c: ast.BinOp(left=c, op=ast.Sub(), right=_const(1))))
        out.append((2.0, lambda c: ast.UnaryOp(op=ast.USub(), operand=c)))
    if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load) and field != "func":
        for other in names:
            if other != child.id:
                out.append((3.0, lambda c, o=other: ast.Name(id=o, ctx=ast.Load())))
    return out


def _children(parent):
    """(field, index or None, child expr) for each expression child."""
    for field, value in ast.iter_fields(parent):
        if isinstance(value, ast.expr):
            yield field, None, value
        elif isinstance(value, list):
            for index, item in enumerate(value):
                if isinstance(item, ast.expr):
                    yield field, index, item


def _variable_names(tree):
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
    return sorted(names)


def _setchild(parent, field, index, value):
    if index is None:
        setattr(parent, field, value)
    else:
        getattr(parent, field)[index] = value


def _enumerate(tree):
    """All single-edit mutants as (cost, order, tree)."""
    names = _variable_names(tree)
    order = 0
    for position, node in enumerate(ast.walk(tree)):
        todo = [(cost, position, None, apply) for cost, apply in _node_edits(node)]
        for field, index, child in _children(node):
            for cost, make in _replacement_edits(child, node, field, names):
                todo.append((cost, position, (field, index), make))
        for cost, pos, slot, apply in todo:
            order += 1
            yield cost, order, _apply(tree, pos, slot, apply)


def _apply(tree, position, slot, apply):
    clone = copy.deepcopy(tree)
    target = list(ast.walk(clone))[position]
    if slot is None:
        apply(target)
    else:
        field, index = slot
        old = getattr(target, field) if index is None else getattr(target, field)[index]
        _setchild(target, field, index, apply(old))
    return ast.fix_missing_locations(clone)


# ---------------------------------------------------------------- tie-breaking probes


def _perturb(value):
    if isinstance(value, bool):
        return [not value]
    if isinstance(value, int):
        return [value + 1, value - 1, 0, -value, value * 2 + 3]
    if isinstance(value, float):
        return [value + 1.0, -value, 0.0]
    if isinstance(value, str):
        return [value[:-1], value + "a", "", value[::-1]]
    if isinstance(value, list):
        out = [value[:-1], value[1:], value[::-1], []]
        if value:
            out += [[*value, value[0]], [*value, value[-1] + 1] if isinstance(value[-1], int) else value]
        return out
    return []


def _probes(examples):
    probes = []
    for example in examples[:6]:
        for name, value in example["args"].items():
            for variant in _perturb(value):
                args = dict(example["args"])
                args[name] = variant
                probes.append(args)
    return probes[:40]


def _crashes(func, probes):
    count = 0
    for args in probes:
        status, _ = _guarded(lambda a=args: func(**copy.deepcopy(a)))
        if status != "ok":
            count += 1
    return count


# ---------------------------------------------------------------- entry point


def _usable(examples):
    return [e for e in examples if isinstance(e, dict) and "args" in e and "expected" in e]


def _search(tree, examples, original):
    """Every mutant that fits all examples, plus the best partial mutant."""
    start = time.monotonic()
    wrong = [e for e in examples if not _passes(original, e)]
    ordered = [*wrong, *(e for e in examples if e not in wrong)]  # fail fast on the informative ones
    fits = []
    partial = (_score(original, examples), None)
    for cost, order, mutant in _enumerate(tree):
        if time.monotonic() - start > TOTAL_LIMIT_S:
            break
        func = _load(mutant)
        if func is None:
            continue
        if _all_pass(func, ordered):
            fits.append((cost, order, mutant, func))
        elif not fits:
            score = _score(func, ordered)
            if score > partial[0]:
                partial = (score, mutant)
    return fits, partial[1]


def _choose(fits, examples):
    low = min(f[0] for f in fits)
    top = [f for f in fits if f[0] <= low + 1e-9]
    probes = _probes(examples) if len(top) > 1 else []
    top.sort(key=lambda f: (_crashes(f[3], probes), f[1]))
    return top[0][2]


def repair(source: str, examples: list[dict]) -> str:
    """Return a corrected version of `source` (the same text if it already fits the examples)."""
    examples = _usable(examples)
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source
    original = _load(tree)
    if original is None or not examples or _all_pass(original, examples):
        return source
    fits, partial = _search(tree, examples, original)
    best = _choose(fits, examples) if fits else partial
    return source if best is None else ast.unparse(best) + "\n"
