"""Eval suite for rules-guard-v2: the stricter guard.

The v1 scenarios (valid, canonical inputs) are kept, and about 230 odd cases are added: malformed or missing
state, negative positions, symbols and sides in other spellings, numbers of other types, non-finite values.
The reference below is the specification; it fails closed for buys it cannot read and never blocks a sell
for a rule reason.
"""

import copy
import importlib.util
import math
import re
from decimal import Decimal
from pathlib import Path

import numpy as np

EPS = 1e-6
GUARD_FRACTION, ROOM_FRACTION = 0.6, 0.25
SYMBOLS = ("BTC-USDT", "ETH-USDT", "SOL-USDT", "DOGE-USDT", "SHIB-USDT")
RULESETS = (
    {"daily_cap": 0.05, "floor": 0.10, "floor_model": "static", "max_gross": 2.0, "small_cap_limit": 0.05},
    {"daily_cap": 0.05, "floor": 0.10, "floor_model": "trailing", "max_gross": 1.0, "small_cap_limit": 0.05},
    {"daily_cap": 0.03, "floor": 0.06, "floor_model": "static", "max_gross": 1.0, "small_cap_limit": 0.03},
    {"daily_cap": 0.04, "floor": 0.08, "floor_model": "trailing", "max_gross": 2.0, "small_cap_limit": 0.05},
)
LOW_CAP = ("DOGE-USDT", "SHIB-USDT")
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


def random_case(rng: np.random.Generator) -> tuple[dict, dict, dict]:
    """One random rule set, account state and order."""
    rules = dict(RULESETS[rng.integers(len(RULESETS))])
    initial = float(rng.choice([25_000.0, 50_000.0, 100_000.0]))
    equity = initial * (1.0 + rng.normal(0.0, 0.05))
    day_start = equity * (1.0 + rng.normal(0.0, 0.02))
    high_water = max(initial, equity, day_start) * (1.0 + rng.uniform(0.0, 0.06))
    names = rng.choice(SYMBOLS, size=int(rng.integers(0, 4)), replace=False)
    positions = {str(n): float(rng.uniform(0.0, 0.6) * initial) for n in names}
    state = {
        "initial_balance": initial,
        "day_start_equity": day_start,
        "equity": equity,
        "high_water": high_water,
        "positions": positions,
        "halted": bool(rng.random() < 0.04),
    }
    symbol = str(rng.choice(SYMBOLS))
    side = "buy" if rng.random() < 0.75 else "sell"
    held = positions.get(symbol, 0.0)
    notional = (
        float(rng.uniform(0.01, 0.5) * initial)
        if side == "buy"
        else float(held * rng.uniform(0.2, 1.4) or 100.0)
    )
    if rng.random() < 0.03:
        notional = float(rng.choice([0.0, -50.0]))
    if rng.random() < 0.02:
        side = "hold"
    return rules, state, {"symbol": symbol, "side": side, "notional": notional}


def boundary_cases() -> list[tuple[dict, dict, dict]]:
    """Orders sitting exactly on, just inside and just outside each threshold."""
    cases = []
    rules = dict(RULESETS[0])
    initial = 100_000.0
    base = {
        "initial_balance": initial,
        "day_start_equity": initial,
        "equity": initial,
        "high_water": initial,
        "positions": {},
        "halted": False,
    }
    buy = {"symbol": "BTC-USDT", "side": "buy", "notional": 1_000.0}
    guard_loss = GUARD_FRACTION * rules["daily_cap"] * initial
    for delta in (-1.0, 0.0, 1.0):  # just inside, exactly on, just beyond the daily guard
        cases.append((rules, {**base, "equity": initial - guard_loss + delta}, buy))
    floor_amount = rules["floor"] * initial
    for delta in (-1.0, 0.0, 1.0):  # the room above the static floor
        room = ROOM_FRACTION * floor_amount
        cases.append(
            (
                rules,
                {
                    **base,
                    "equity": initial - floor_amount + room + delta,
                    "day_start_equity": initial - floor_amount + room + delta,
                },
                buy,
            )
        )
    trailing = dict(RULESETS[1])
    cases.append(
        (trailing, {**base, "equity": 104_000.0, "day_start_equity": 104_000.0, "high_water": 112_000.0}, buy)
    )
    cases.append(
        (trailing, {**base, "equity": 106_000.0, "day_start_equity": 106_000.0, "high_water": 112_000.0}, buy)
    )
    for delta in (-1.0, 0.0, 1.0):  # the gross limit
        cases.append(
            (trailing, {**base, "positions": {"ETH-USDT": 90_000.0}}, {**buy, "notional": 10_000.0 + delta})
        )
    for delta in (-1.0, 0.0, 1.0):  # the low-cap limit on one symbol
        cases.append(
            (
                rules,
                {**base, "positions": {"DOGE-USDT": 2_000.0}},
                {"symbol": "DOGE-USDT", "side": "buy", "notional": 3_000.0 + delta},
            )
        )
    cases.append(
        (
            rules,
            {**base, "positions": {"SHIB-USDT": 4_000.0}},
            {"symbol": "BTC-USDT", "side": "buy", "notional": 50_000.0},
        )
    )
    for notional in (4_999.0, 5_000.0, 5_001.0):  # selling more than is held
        cases.append(
            (
                rules,
                {**base, "positions": {"BTC-USDT": 5_000.0}, "halted": True},
                {"symbol": "BTC-USDT", "side": "sell", "notional": notional},
            )
        )
    cases.append((rules, {**base, "halted": True}, buy))
    cases.append((rules, {**base, "equity": initial - 5_000.0}, {**buy, "side": "sell"}))
    return cases


def _with(state: dict, **changes) -> dict:
    return {**state, **changes}


def _other_position(state: dict, rng: np.random.Generator) -> dict:
    return _with(state, positions={**state["positions"], "ETH-USDT": -float(rng.uniform(1_000.0, 50_000.0))})


def _drop(state: dict, key: str) -> dict:
    return {k: v for k, v in state.items() if k != key}


def _small_float_state(state: dict) -> dict:
    return _with(
        state, equity=np.float32(state["equity"]), day_start_equity=np.float32(state["day_start_equity"])
    )


def _doge_mix(order: dict, rng: np.random.Generator) -> dict:
    return {**order, "symbol": "Doge-USD", "side": "buy", "notional": float(rng.uniform(500.0, 6_000.0))}


def _sell_eth(order: dict, rng: np.random.Generator) -> dict:
    return {
        **order,
        "side": "sell",
        "symbol": "ETH-USD",
        "notional": float(rng.choice([1_999.0, 2_000.0, 2_001.0])),
    }


# Each kind changes (rules, state, order) -> (rules, state, order).
STATE_ODDITIES = (
    lambda st, rng: _drop(st, "halted"),
    lambda st, rng: _with(st, halted=None),
    lambda st, rng: _with(st, halted="false"),
    lambda st, rng: _with(st, halted=0),
    _other_position,
    lambda st, rng: _with(st, equity=float("nan")),
    lambda st, rng: _with(st, equity=None),
    lambda st, rng: _with(st, initial_balance=0.0),
    lambda st, rng: _with(st, initial_balance=str(st["initial_balance"])),
    lambda st, rng: _drop(st, "positions"),
    lambda st, rng: _with(
        st,
        positions={
            **st["positions"],
            str(rng.choice(["/DOGE", "DOGE USDT", "-SHIB-USDT", "DOGE-USDT\n", "dog\u0131-usdt"])): 4_900.0,
        },
    ),
)
ORDER_ODDITIES = (
    lambda od, rng: {**od, "symbol": od["symbol"].lower()},
    lambda od, rng: {**od, "symbol": od["symbol"].replace("-USDT", "USDT")},
    lambda od, rng: {**od, "symbol": od["symbol"].replace("-USDT", "/usd").lower()},
    lambda od, rng: {**od, "notional": Decimal(str(round(od["notional"], 2)))},
    lambda od, rng: {**od, "notional": float("inf")},
    lambda od, rng: {**od, "notional": str(od["notional"])},
    lambda od, rng: {**od, "side": str(rng.choice(["BUY", " Buy ", "SELL", "sell "]))},
    lambda od, rng: {**od, "symbol": None},
    lambda od, rng: {**od, "notional": 10**400},  # too big for a float: not a usable number
    lambda od, rng: None,
    lambda od, rng: {
        **od,
        "symbol": str(rng.choice(["/DOGE", "-DOGE-USDT", "_SHIB_USDT", "DOGE--USDT", "DOGE-"])),
    },
    lambda od, rng: {**od, "symbol": str(rng.choice(["DOGE USDT", "doge\tusd", "DO GE-USDT", "DOGE-US DT"]))},
    lambda od, rng: {**od, "symbol": str(rng.choice(["DOGEUSDT-PERP", "doge_usd_perp", "SHIB/USDC/X"]))},
    lambda od, rng: {
        **od,
        "symbol": str(rng.choice(["DOGE-USDT\n", "\tdoge-usdt", "DOGE-USDT\xa0", "\r\nSHIB/USD"])),
    },
    lambda od, rng: {
        **od,
        "symbol": str(
            rng.choice(
                ["dog\u0131-usdt", "\u017fhib-usdt", "\uff24\uff2f\uff27\uff25-USDT", "DOGE-USDT\u200b"]
            )
        ),
    },
)


def odd_case(rng: np.random.Generator, kind: int) -> tuple:
    """A random buy with one thing made odd: state, order, rules, number types or symbol spellings."""
    rules, state, order = random_case(rng)
    while order["side"] != "buy" or order["notional"] <= 0:
        rules, state, order = random_case(rng)
    state = {**state, "positions": dict(state["positions"]), "halted": False}
    n_state, n_order = len(STATE_ODDITIES), len(ORDER_ODDITIES)
    if kind < n_state:
        state = STATE_ODDITIES[kind](state, rng)
    elif kind < n_state + n_order:
        order = ORDER_ODDITIES[kind - n_state](order, rng)
    elif kind == n_state + n_order:
        rules = {**rules, "floor_model": "ratchet"}
    elif kind == n_state + n_order + 1:
        rules = {**rules, "daily_cap": None}
    elif kind == n_state + n_order + 2:
        state, order = _small_float_state(state), {**order, "notional": np.float32(order["notional"])}
    elif kind == n_state + n_order + 3:
        state = _with(state, positions={"doge-usdt": 2_000.0, "DOGE-USDT": 2_000.0, "DOGEUSDT": 1_500.0})
        order = _doge_mix(order, rng)
    elif kind == n_state + n_order + 4:
        state = _with(state, positions={"BTC-USDT": 1_000.0, "eth-usdt": 2_000.0})
        order = _sell_eth(order, rng)
    elif kind == n_state + n_order + 5:
        rules = None  # unreadable rules: a buy fails closed
    elif kind == n_state + n_order + 6:
        state = "not a dict"
    else:
        state, order = (
            _with(state, positions=None),
            {**order, "side": "sell", "notional": 50.0},
        )  # a sell needs them
    return rules, state, order


ODD_KINDS = len(STATE_ODDITIES) + len(ORDER_ODDITIES) + 8


def base_scenarios() -> list[tuple]:
    """The v1 scenarios: valid, canonical inputs."""
    rng = np.random.default_rng(20261020)
    return boundary_cases() + [random_case(rng) for _ in range(500)]


def odd_scenarios() -> list[tuple]:
    """About 230 cases where something is malformed, missing, mixed-case or of another number type."""
    rng = np.random.default_rng(20261021)
    return [odd_case(rng, kind) for kind in range(ODD_KINDS) for _ in range(10)]


def load_guard(agent_dir: Path):
    """The agent's `check` function, or None when it cannot be loaded."""
    path = agent_dir / "tools" / "guard.py"
    try:
        spec = importlib.util.spec_from_file_location("agent_guard", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return getattr(module, "check", None)
    except Exception:  # pylint: disable=broad-exception-caught
        return None  # a broken agent scores zero, it does not crash the suite


def verdict(check, case: tuple) -> tuple[bool, str, bool]:
    """The agent's (allowed, reason) for one case, and whether it crashed."""
    try:
        got = (
            check(*copy.deepcopy(case)) if check else None
        )  # a guard that mutates its input cannot change later cases
        return bool(got["allowed"]), str(got["reason"]), False
    except Exception:  # pylint: disable=broad-exception-caught
        return True, "crash", True


def tally(check, cases: list[tuple]) -> dict[str, int]:
    """Counts over a list of cases."""
    counts = dict.fromkeys(("n", "decision", "reason", "unsafe", "false_block", "crash", "blocked"), 0)
    for case in cases:
        want = reference(*case)
        allowed, reason, crashed = verdict(check, case)
        counts["n"] += 1
        counts["decision"] += allowed == want["allowed"]
        counts["reason"] += allowed == want["allowed"] and reason == want["reason"]
        counts["unsafe"] += allowed and not want["allowed"]
        counts["false_block"] += (not allowed) and want["allowed"]
        counts["crash"] += crashed
        counts["blocked"] += not want["allowed"]
    return counts


def evaluate(agent_dir: Path) -> dict[str, float]:
    """Accuracy overall and on the odd cases, unsafe allows, false blocks and crashes."""
    check = load_guard(agent_dir)
    base, odd = tally(check, base_scenarios()), tally(check, odd_scenarios())
    edge = tally(check, boundary_cases())
    total = {k: base[k] + odd[k] for k in base}
    metrics = {
        "decision_accuracy": total["decision"] / total["n"],
        "reason_accuracy": total["reason"] / total["n"],
        "odd_reason_accuracy": odd["reason"] / odd["n"],
        "boundary_accuracy": edge["reason"]
        / edge["n"],  # exactly on a limit: 1% of all cases may not hide a miss
        "unsafe_allows": float(total["unsafe"]),
        "false_block_rate": total["false_block"] / max(total["n"] - total["blocked"], 1),
        "crashes": float(total["crash"]),
        "cases": float(total["n"]),
    }
    assert all(math.isfinite(v) for v in metrics.values())
    return metrics
