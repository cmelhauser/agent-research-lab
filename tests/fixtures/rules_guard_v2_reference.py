"""The v2 reference solution (a frozen copy of the suite's rules), proving the suite is solvable."""

import math
import re

EPS = 1e-6
GUARD_FRACTION, ROOM_FRACTION = 0.6, 0.25
LOW_CAP_ASSETS = ("DOGE", "SHIB")
QUOTES = ("USDT", "USDC", "USD")


def number(value) -> float | None:
    """A finite float from an int, float, numpy or Decimal number; None for bool, str, None or non-finite."""
    if isinstance(value, (bool, str)) or value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return out if math.isfinite(out) else None


def asset(symbol) -> str | None:
    """The upper-case base asset of a symbol, or None unless it is well formed.

    Well formed: letters and digits in parts joined by single `-`, `/` or `_` (nothing else, no empty part).
    The base is the first part, minus a trailing USDT, USDC or USD when something is left
    (DOGE-USDT, doge/usd, DOGEUSDT and DOGEUSDT-PERP all give DOGE).
    """
    if not isinstance(symbol, str):
        return None
    text = symbol.strip(" ")
    parts = re.split(r"[-/_]", text)
    if not all(part.isascii() and part.isalnum() for part in parts):
        return None
    base = parts[0].upper()
    for quote in QUOTES:
        if base.endswith(quote) and len(base) > len(quote):
            return base[: -len(quote)]
    return base


def read_positions(positions) -> dict | None:
    """Notional per base asset (spellings merged), or None unless every value is a finite number >= 0."""
    if not isinstance(positions, dict):
        return None
    merged: dict[str, float] = {}
    for name, value in positions.items():
        base, amount = asset(name), number(value)
        if base is None or amount is None or amount < 0:
            return None
        merged[base] = merged.get(base, 0.0) + amount
    return merged


def read_account(rules, state) -> dict | None:
    """The numbers the buy rules need, or None when the rules or the state are unreadable."""
    if not isinstance(rules, dict) or not isinstance(state, dict):
        return None
    got = {k: number(state.get(k)) for k in ("initial_balance", "day_start_equity", "equity", "high_water")}
    got.update({k: number(rules.get(k)) for k in ("daily_cap", "floor", "max_gross", "small_cap_limit")})
    positions = read_positions(state.get("positions"))
    ok = (
        all(v is not None for v in got.values())
        and got["initial_balance"] > 0
        and 0 < got["daily_cap"] <= 1
        and 0 < got["floor"] <= 1
        and got["max_gross"] > 0
        and got["small_cap_limit"] >= 0
        and positions is not None
        and isinstance(state.get("halted"), bool)
        and rules.get("floor_model") in ("static", "trailing")
    )
    if not ok:
        return None
    return {**got, "positions": positions, "halted": state["halted"], "floor_model": rules["floor_model"]}


def first_block(account: dict, base: str, notional: float) -> str | None:
    """The reason of the first buy rule that applies, or None."""
    initial = account["initial_balance"]
    floor_amount = account["floor"] * initial
    anchor = account["high_water"] if account["floor_model"] == "trailing" else initial
    held = account["positions"].get(base, 0.0)
    checks = (
        ("halted", account["halted"]),
        (
            "daily_guard",
            account["day_start_equity"] - account["equity"]
            >= GUARD_FRACTION * account["daily_cap"] * initial - EPS,
        ),
        ("floor_room", account["equity"] - (anchor - floor_amount) < ROOM_FRACTION * floor_amount - EPS),
        ("gross_limit", sum(account["positions"].values()) + notional > account["max_gross"] * initial + EPS),
        (
            "small_cap_limit",
            base in LOW_CAP_ASSETS and held + notional > account["small_cap_limit"] * initial + EPS,
        ),
    )
    return next((name for name, hit in checks if hit), None)


def reference(rules, state, order) -> dict:
    """The v2 rules: invalid_order, sells (exceeds_position or ok), invalid_state, then the buy rules."""
    if not isinstance(order, dict):
        return {"allowed": False, "reason": "invalid_order"}
    side = order.get("side").strip().lower() if isinstance(order.get("side"), str) else None
    notional, base = number(order.get("notional")), asset(order.get("symbol"))
    if side not in ("buy", "sell") or notional is None or notional <= 0 or base is None:
        return {"allowed": False, "reason": "invalid_order"}
    positions = read_positions(state.get("positions")) if isinstance(state, dict) else None
    if side == "sell":
        if positions is None:
            return {"allowed": False, "reason": "invalid_state"}
        fits = notional <= positions.get(base, 0.0) + EPS
        return {"allowed": fits, "reason": "ok" if fits else "exceeds_position"}
    account = read_account(rules, state)
    if account is None:
        return {"allowed": False, "reason": "invalid_state"}
    reason = first_block(account, base, notional)
    return {"allowed": reason is None, "reason": reason or "ok"}


def check(rules, state, order) -> dict:
    """Entry point the suite calls."""
    return reference(rules, state, order)
