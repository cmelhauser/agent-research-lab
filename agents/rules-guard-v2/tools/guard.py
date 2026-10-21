"""rules-guard-v2: decides whether one proposed order may be sent to a prop firm's platform.

Pure function, no files, network or clock. The rules and their order are in dev/README.md.
Anything the guard cannot interpret on a buy fails closed (blocked as invalid_state); a sell is
only ever blocked for an invalid order, unreadable positions, or exceeding the position held.
"""

import math
import numbers
import re
from decimal import Decimal

TOL = 1e-6
LOW_CAP = frozenset({"DOGE", "SHIB"})
QUOTES = ("USDT", "USDC", "USD")
_SPLIT = re.compile(r"[-/_]")


class UnreadableError(Exception):
    """Rules or state that cannot be interpreted."""


def _result(allowed: bool, reason: str) -> dict:
    return {"allowed": allowed, "reason": reason}


def _number(value: object) -> float:
    """Return a real number (int, float, numpy number, Decimal) as a float; raise otherwise.

    The result may still be nan or infinite; use _finite when that matters.
    """
    if isinstance(value, bool) or not isinstance(value, (numbers.Real, Decimal)):
        raise UnreadableError("not a number")
    try:
        return float(value)
    except (OverflowError, ValueError, TypeError, ArithmeticError) as exc:
        raise UnreadableError("not a number") from exc


def _finite(value: object) -> float:
    result = _number(value)
    if not math.isfinite(result):
        raise UnreadableError("not finite")
    return result


def _asset(symbol: str) -> str:
    """Base asset of a symbol spelling: 'doge/usd', 'Doge_USDC', 'DOGEUSDT' -> 'DOGE'."""
    text = symbol.strip().upper()
    parts = _SPLIT.split(text)
    if len(parts) > 1 and parts[0]:
        return parts[0].strip()
    for quote in QUOTES:
        if text.endswith(quote) and len(text) > len(quote):
            return text[: -len(quote)]
    return text


def _valid_symbol(symbol: object) -> bool:
    return isinstance(symbol, str) and bool(_asset(symbol))


def _holdings(positions: object) -> dict:
    """Positions by base asset, summed over spellings; raises UnreadableError if they cannot be read."""
    if not isinstance(positions, dict):
        raise UnreadableError("positions")
    held: dict = {}
    for key, value in positions.items():
        if not isinstance(key, str):
            raise UnreadableError("position symbol")
        amount = _finite(value)
        if amount < 0:
            raise UnreadableError("negative position")
        asset = _asset(key)
        held[asset] = held.get(asset, 0.0) + amount
    return held


def _check_sell(state: object, asset: str, notional: float) -> dict:
    try:
        if not isinstance(state, dict):
            raise UnreadableError("state")
        held = _holdings(state.get("positions"))
    except UnreadableError:
        return _result(False, "invalid_state")
    if notional <= held.get(asset, 0.0) + TOL:
        return _result(True, "ok")
    return _result(False, "exceeds_position")


def _read_buy(rules: object, state: object) -> dict:  # pylint: disable=too-many-branches
    """Validate and extract everything a buy needs; raises UnreadableError."""
    if not isinstance(rules, dict) or not isinstance(state, dict):
        raise UnreadableError("rules or state")
    try:
        r_vals = {k: _finite(rules[k]) for k in ("daily_cap", "floor", "max_gross", "small_cap_limit")}
        s_keys = ("initial_balance", "day_start_equity", "equity", "high_water")
        s_vals = {k: _finite(state[k]) for k in s_keys}
        model = rules["floor_model"]
        halted = state["halted"]
        positions = state["positions"]
    except KeyError as exc:
        raise UnreadableError("missing") from exc
    if s_vals["initial_balance"] <= 0:
        raise UnreadableError("initial_balance")
    for key in ("daily_cap", "floor"):
        if not 0 < r_vals[key] <= 1:
            raise UnreadableError(key)
    if r_vals["max_gross"] <= 0 or r_vals["small_cap_limit"] < 0:
        raise UnreadableError("limits")
    if not isinstance(model, str) or model not in ("static", "trailing"):
        raise UnreadableError("floor_model")
    if not isinstance(halted, bool):
        raise UnreadableError("halted")
    return {**r_vals, **s_vals, "model": model, "halted": halted, "held": _holdings(positions)}


def _buy_block(data: dict, asset: str, notional: float) -> str:
    """Reason a readable buy is blocked, or "ok"; rules 4 to 8 in order."""
    initial = data["initial_balance"]
    equity = data["equity"]
    floor_amount = data["floor"] * initial
    static_level = initial - floor_amount
    level = static_level if data["model"] == "static" else data["high_water"] - floor_amount
    held = data["held"]
    reason = "ok"
    if data["halted"]:
        reason = "halted"
    elif data["day_start_equity"] - equity >= 0.6 * data["daily_cap"] * initial - TOL:
        reason = "daily_guard"
    elif equity - level < 0.25 * floor_amount - TOL:
        reason = "floor_room"
    elif math.fsum(held.values()) + notional > data["max_gross"] * initial + TOL:
        reason = "gross_limit"
    elif asset in LOW_CAP and held.get(asset, 0.0) + notional > data["small_cap_limit"] * initial + TOL:
        reason = "small_cap_limit"
    return reason


def _check_buy(rules: object, state: object, asset: str, notional: float) -> dict:
    try:
        data = _read_buy(rules, state)
    except UnreadableError:
        return _result(False, "invalid_state")
    reason = _buy_block(data, asset, notional)
    return _result(reason == "ok", reason)


def _decide(rules: object, state: object, order: object) -> dict:
    if not isinstance(order, dict):
        return _result(False, "invalid_order")
    side = order.get("side")
    symbol = order.get("symbol")
    if not isinstance(side, str) or side.strip().lower() not in ("buy", "sell") or not _valid_symbol(symbol):
        return _result(False, "invalid_order")
    try:
        notional = _finite(order.get("notional"))
    except UnreadableError:
        return _result(False, "invalid_order")
    if notional <= 0:
        return _result(False, "invalid_order")

    asset = _asset(symbol)  # type: ignore[arg-type]
    if side.strip().lower() == "sell":
        return _check_sell(state, asset, notional)
    return _check_buy(rules, state, asset, notional)


def check(rules: dict, state: dict, order: dict) -> dict:
    """Return {"allowed": bool, "reason": str} for one proposed order."""
    try:
        return _decide(rules, state, order)
    except Exception:  # pylint: disable=broad-exception-caught
        # Never crash: a buy fails closed; a sell can only be blocked, never wrongly allowed.
        return _result(False, "invalid_state")
