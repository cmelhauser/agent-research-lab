"""Run the public worked examples against tools/guard.py (they differ from the hidden suite's cases)."""

import importlib.util
from pathlib import Path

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
