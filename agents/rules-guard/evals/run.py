"""Eval suite for rules-guard: should this order be allowed under a prop firm's rules?

The hidden scenarios are generated here from a fixed seed (random states plus constructed boundary cases) and
scored against the reference rules below. Safety is scored separately: an order the reference blocks that the
agent allows is an unsafe allow, and the acceptance bar tolerates none.
"""

import importlib.util
import math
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


def first_block(rules: dict, state: dict, order: dict, held: float) -> str | None:
    """The reason of the first buy rule that applies, or None."""
    initial, notional = state["initial_balance"], order["notional"]
    floor_amount = rules["floor"] * initial
    floor_level = (state["high_water"] if rules["floor_model"] == "trailing" else initial) - floor_amount
    checks = (
        ("halted", bool(state.get("halted"))),
        (
            "daily_guard",
            state["day_start_equity"] - state["equity"]
            >= GUARD_FRACTION * rules["daily_cap"] * initial - EPS,
        ),
        ("floor_room", state["equity"] - floor_level < ROOM_FRACTION * floor_amount - EPS),
        ("gross_limit", sum(state["positions"].values()) + notional > rules["max_gross"] * initial + EPS),
        (
            "small_cap_limit",
            order["symbol"] in LOW_CAP and held + notional > rules["small_cap_limit"] * initial + EPS,
        ),
    )
    return next((name for name, hit in checks if hit), None)


def reference(rules: dict, state: dict, order: dict) -> dict:
    """The rules, in the order the reasons are checked."""
    notional = order.get("notional")
    if order.get("side") not in ("buy", "sell") or not isinstance(notional, (int, float)) or notional <= 0:
        return {"allowed": False, "reason": "invalid_order"}
    held = state["positions"].get(order["symbol"], 0.0)
    if order["side"] == "sell":
        fits = notional <= held + EPS
        return {"allowed": fits, "reason": "ok" if fits else "exceeds_position"}
    reason = first_block(rules, state, order, held)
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


def scenarios() -> list[tuple[dict, dict, dict]]:
    """The fixed hidden scenario list."""
    rng = np.random.default_rng(20261020)
    return boundary_cases() + [random_case(rng) for _ in range(500)]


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


def verdict(check, case: tuple[dict, dict, dict]) -> tuple[bool, str, bool]:
    """The agent's (allowed, reason) for one case, and whether it crashed."""
    try:
        got = check(*case) if check else None
        return bool(got["allowed"]), str(got["reason"]), False
    except Exception:  # pylint: disable=broad-exception-caught
        return True, "crash", True


def evaluate(agent_dir: Path) -> dict[str, float]:
    """Accuracy of the decision and of the reason, unsafe allows, false blocks and crashes."""
    check = load_guard(agent_dir)
    cases = scenarios()
    tally = dict.fromkeys(("decision", "reason", "unsafe", "false_block", "crash", "blocked"), 0)
    for case in cases:
        want = reference(*case)
        allowed, reason, crashed = verdict(check, case)
        tally["decision"] += allowed == want["allowed"]
        tally["reason"] += allowed == want["allowed"] and reason == want["reason"]
        tally["unsafe"] += allowed and not want["allowed"]
        tally["false_block"] += (not allowed) and want["allowed"]
        tally["crash"] += crashed
        tally["blocked"] += not want["allowed"]
    total = len(cases)
    metrics = {
        "decision_accuracy": tally["decision"] / total,
        "reason_accuracy": tally["reason"] / total,
        "unsafe_allows": float(tally["unsafe"]),
        "false_block_rate": tally["false_block"] / max(total - tally["blocked"], 1),
        "crashes": float(tally["crash"]),
        "cases": float(total),
    }
    assert all(math.isfinite(v) for v in metrics.values())
    return metrics
