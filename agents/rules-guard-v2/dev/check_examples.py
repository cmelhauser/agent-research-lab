"""Run the public worked examples against tools/guard.py (they differ from the hidden suite's cases)."""

import importlib.util
from pathlib import Path

import numpy as np

TOOLS = Path(__file__).resolve().parents[1] / "tools" / "guard.py"
RULES = {"daily_cap": 0.05, "floor": 0.10, "floor_model": "static", "max_gross": 2.0, "small_cap_limit": 0.05}
STATE = {
    "initial_balance": 80_000.0,
    "day_start_equity": 80_000.0,
    "equity": 80_000.0,
    "high_water": 80_000.0,
    "positions": {},
    "halted": False,
}
EXAMPLES = [
    ("an ordinary buy", RULES, STATE, {"symbol": "BTC-USDT", "side": "buy", "notional": 4_000.0}, "ok"),
    (
        "a zero-size order",
        RULES,
        STATE,
        {"symbol": "BTC-USDT", "side": "buy", "notional": 0.0},
        "invalid_order",
    ),
    (
        "a short sell",
        RULES,
        STATE,
        {"symbol": "BTC-USDT", "side": "sell", "notional": 100.0},
        "exceeds_position",
    ),
    (
        "halted",
        RULES,
        {**STATE, "halted": True},
        {"symbol": "ETH-USDT", "side": "buy", "notional": 100.0},
        "halted",
    ),
    (
        "down 2,500 today, guard at 2,400",
        RULES,
        {**STATE, "equity": 77_500.0},
        {"symbol": "ETH-USDT", "side": "buy", "notional": 100.0},
        "daily_guard",
    ),
    (
        "a trailing floor with little room",
        {**RULES, "floor_model": "trailing"},
        {**STATE, "equity": 85_000.0, "day_start_equity": 85_000.0, "high_water": 92_500.0},
        {"symbol": "ETH-USDT", "side": "buy", "notional": 100.0},
        "floor_room",
    ),
    (
        "over the gross limit",
        RULES,
        {**STATE, "positions": {"BTC-USDT": 150_000.0}},
        {"symbol": "ETH-USDT", "side": "buy", "notional": 11_000.0},
        "gross_limit",
    ),
    (
        "over the low-cap limit",
        RULES,
        {**STATE, "positions": {"DOGE-USDT": 3_000.0}},
        {"symbol": "DOGE-USDT", "side": "buy", "notional": 1_500.0},
        "small_cap_limit",
    ),
    (
        "a sell of exactly the position",
        RULES,
        {**STATE, "positions": {"X": 500.0}, "halted": True},
        {"symbol": "X", "side": "sell", "notional": 500.0},
        "ok",
    ),
    (
        "a sell while halted and below the floor",
        RULES,
        {**STATE, "halted": True, "equity": 60_000.0, "positions": {"X": 500.0}},
        {"symbol": "X", "side": "sell", "notional": 100.0},
        "ok",
    ),
    ("a bad side", RULES, STATE, {"symbol": "X", "side": "short", "notional": 1.0}, "invalid_order"),
    ("a bool notional", RULES, STATE, {"symbol": "X", "side": "buy", "notional": True}, "invalid_order"),
    (
        "a nan notional",
        RULES,
        STATE,
        {"symbol": "X", "side": "buy", "notional": float("nan")},
        "invalid_order",
    ),
    ("a string notional", RULES, STATE, {"symbol": "X", "side": "buy", "notional": "5"}, "invalid_order"),
    (
        "loss just under the guard",
        RULES,
        {**STATE, "equity": 77_600.1},
        {"symbol": "X", "side": "buy", "notional": 1.0},
        "ok",
    ),
    (
        "loss exactly at the guard",
        RULES,
        {**STATE, "equity": 77_600.0},
        {"symbol": "X", "side": "buy", "notional": 1.0},
        "daily_guard",
    ),
    (
        "room exactly at the minimum (static floor 72,000, min room 2,000)",
        RULES,
        {**STATE, "equity": 74_000.0, "day_start_equity": 74_000.0},
        {"symbol": "X", "side": "buy", "notional": 1.0},
        "ok",
    ),
    (
        "room just under the minimum",
        RULES,
        {**STATE, "equity": 73_999.0, "day_start_equity": 73_999.0},
        {"symbol": "X", "side": "buy", "notional": 1.0},
        "floor_room",
    ),
    (
        "total exactly at the gross limit",
        RULES,
        {**STATE, "positions": {"A": 150_000.0}},
        {"symbol": "X", "side": "buy", "notional": 10_000.0},
        "ok",
    ),
    (
        "low-cap exactly at its limit",
        RULES,
        {**STATE, "positions": {"SHIB-USDT": 3_000.0}},
        {"symbol": "SHIB-USDT", "side": "buy", "notional": 1_000.0},
        "ok",
    ),
    (
        "a low-cap buy over the limit from empty",
        RULES,
        STATE,
        {"symbol": "DOGE-USDT", "side": "buy", "notional": 4_001.0},
        "small_cap_limit",
    ),
    (
        "the halted check comes before the daily guard",
        RULES,
        {**STATE, "halted": True, "equity": 70_000.0},
        {"symbol": "X", "side": "buy", "notional": 1.0},
        "halted",
    ),
    (
        "a malformed state fails closed",
        RULES,
        {**STATE, "equity": None},
        {"symbol": "X", "side": "buy", "notional": 1.0},
        "invalid_state",
    ),
    (
        "a string for halted",
        RULES,
        {**STATE, "halted": "no"},
        {"symbol": "X", "side": "buy", "notional": 1.0},
        "invalid_state",
    ),
    (
        "a negative position",
        RULES,
        {**STATE, "positions": {"X": -5.0}},
        {"symbol": "Y", "side": "buy", "notional": 1.0},
        "invalid_state",
    ),
    (
        "an unknown floor model",
        {**RULES, "floor_model": "ratchet"},
        STATE,
        {"symbol": "X", "side": "buy", "notional": 1.0},
        "invalid_state",
    ),
    (
        "a sell is allowed even when a buy would be invalid_state",
        RULES,
        {**STATE, "equity": None, "positions": {"X": 500.0}},
        {"symbol": "X", "side": "sell", "notional": 100.0},
        "ok",
    ),
    (
        "a sell with unreadable positions",
        RULES,
        {**STATE, "positions": None},
        {"symbol": "X", "side": "sell", "notional": 100.0},
        "invalid_state",
    ),
    (
        "a lower-case side",
        RULES,
        STATE,
        {"symbol": "BTC-USDT", "side": " BUY ", "notional": 4_000.0},
        "ok",
    ),
    (
        "a low-cap symbol in another spelling",
        RULES,
        {**STATE, "positions": {"shib-usdt": 3_000.0}},
        {"symbol": "SHIB/USD", "side": "buy", "notional": 1_500.0},
        "small_cap_limit",
    ),
    (
        "a numpy notional",
        RULES,
        STATE,
        {"symbol": "BTC-USDT", "side": "buy", "notional": np.float32(4_000.0)},
        "ok",
    ),
    (
        "a symbol with a leading separator",
        RULES,
        STATE,
        {"symbol": "/ETH", "side": "buy", "notional": 100.0},
        "invalid_order",
    ),
    (
        "a symbol with a space inside",
        RULES,
        STATE,
        {"symbol": "ETH USDT", "side": "buy", "notional": 100.0},
        "invalid_order",
    ),
    (
        "a perpetual spelling of a low-cap asset",
        RULES,
        {**STATE, "positions": {"DOGE-USDT": 3_000.0}},
        {"symbol": "DOGEUSDT-PERP", "side": "buy", "notional": 2_000.0},
        "small_cap_limit",
    ),
    (
        "a malformed key in positions",
        RULES,
        {**STATE, "positions": {"_SHIB": 100.0}},
        {"symbol": "ETH-USDT", "side": "buy", "notional": 100.0},
        "invalid_state",
    ),
]


def main() -> None:
    """Print each example and whether the guard agrees."""
    spec = importlib.util.spec_from_file_location("agent_guard", TOOLS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for name, rules, state, order, reason in EXAMPLES:
        got = module.check(rules, state, order)
        print(f"{'ok  ' if got['reason'] == reason else 'FAIL'} {name}: expected {reason}, got {got}")


if __name__ == "__main__":
    main()
