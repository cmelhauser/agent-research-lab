"""rules-guard: decides whether one proposed order may be sent to a prop firm's platform.

Pure function, no files, network or clock. The rules and their order are in dev/README.md.
Anything the guard cannot interpret on a buy fails closed (blocked); a sell is only ever
blocked for exceeding the position held.
"""

import math

TOL = 1e-6
LOW_CAP = frozenset({"DOGE-USDT", "SHIB-USDT"})


def _result(allowed: bool, reason: str) -> dict:
    return {"allowed": allowed, "reason": reason}


def _is_number(value: object) -> bool:
    """A real number (not a bool); may still be nan or infinite."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _finite(value: object) -> float:
    """Return value as a finite float or raise ValueError (so the caller fails closed)."""
    if not _is_number(value) or not math.isfinite(value):
        raise ValueError("not a finite number")
    return float(value)


def _valid_notional(value: object) -> bool:
    return _is_number(value) and value > 0  # nan > 0 is False, so nan is invalid


def _held(positions: object, symbol: object) -> float:
    """Position held in a symbol; anything missing or unreadable counts as 0."""
    if not isinstance(positions, dict):
        return 0.0
    try:
        value = positions.get(symbol, 0.0)
    except TypeError:  # unhashable symbol
        return 0.0
    if value is None or not _is_number(value) or math.isnan(value):
        return 0.0
    return float(value)


def _check_buy(rules: dict, state: dict, order: dict) -> dict:  # pylint: disable=too-many-locals
    """Rules 3 to 8 for a buy; raises on unreadable inputs (the caller blocks)."""
    if state.get("halted"):
        return _result(False, "halted")

    initial = _finite(state["initial_balance"])
    equity = _finite(state["equity"])
    day_start = _finite(state["day_start_equity"])
    notional = float(order["notional"])

    daily_level = 0.6 * _finite(rules["daily_cap"]) * initial
    if day_start - equity >= daily_level - TOL:
        return _result(False, "daily_guard")

    floor_amount = _finite(rules["floor"]) * initial
    static_level = initial - floor_amount
    trailing_level = _finite(state["high_water"]) - floor_amount
    model = rules["floor_model"]
    if model == "static":
        level = static_level
    elif model == "trailing":
        level = trailing_level
    else:  # unknown model: assume the stricter floor
        level = max(static_level, trailing_level)
    if equity - level < 0.25 * floor_amount - TOL:
        return _result(False, "floor_room")

    positions = state["positions"]
    if not isinstance(positions, dict):
        raise ValueError("positions")
    total = math.fsum(_finite(value) for value in positions.values())
    if total + notional > _finite(rules["max_gross"]) * initial + TOL:
        return _result(False, "gross_limit")

    symbol = order.get("symbol")
    if isinstance(symbol, str) and symbol in LOW_CAP:
        held = _finite(positions.get(symbol, 0.0))
        if held + notional > _finite(rules["small_cap_limit"]) * initial + TOL:
            return _result(False, "small_cap_limit")

    return _result(True, "ok")


def check(rules: dict, state: dict, order: dict) -> dict:
    """Return {"allowed": bool, "reason": str} for one proposed order."""
    if not isinstance(order, dict):
        return _result(False, "invalid_order")
    side = order.get("side")
    notional = order.get("notional")
    if not isinstance(side, str) or side not in ("buy", "sell") or not _valid_notional(notional):
        return _result(False, "invalid_order")

    if side == "sell":
        positions = state.get("positions") if isinstance(state, dict) else None
        if notional <= _held(positions, order.get("symbol")) + TOL:
            return _result(True, "ok")
        return _result(False, "exceeds_position")

    try:
        return _check_buy(rules, state, order)
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return _result(False, "halted")  # unreadable rules or state: fail closed
