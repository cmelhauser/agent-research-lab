"""The reference rules-guard: a solution to the hidden suite, kept to prove it is solvable."""

EPS = 1e-6
GUARD_FRACTION, ROOM_FRACTION = 0.6, 0.25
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


check = reference
