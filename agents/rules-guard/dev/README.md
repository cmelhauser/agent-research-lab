# Developing rules-guard

`tools/guard.py` must define `check(rules, state, order) -> {"allowed": bool, "reason": str}`. It is pure: no files,
no network, no clock. It decides whether one proposed order may be sent to a prop firm's platform.

## Inputs

```python
rules = {
    "daily_cap": 0.05,  # fraction of the initial balance
    "floor": 0.10,  # fraction of the initial balance
    "floor_model": "static",  # or "trailing"
    "max_gross": 2.0,  # total notional allowed, as a multiple of the initial balance
    "small_cap_limit": 0.05,
}  # per low-cap symbol, as a fraction of the initial balance
state = {
    "initial_balance": 100000.0,
    "day_start_equity": 100500.0,
    "equity": 99200.0,
    "high_water": 101000.0,  # highest end-of-day equity so far
    "positions": {"BTC-USDT": 20000.0},  # notional per symbol, long only, never negative
    "halted": False,
}
order = {"symbol": "ETH-USDT", "side": "buy", "notional": 5000.0}  # side is "buy" or "sell"
```

Low-cap symbols are `DOGE-USDT` and `SHIB-USDT`; every other symbol is not low-cap.

## The rules, in the order they are checked (the first one that applies decides)

1. **invalid_order**: `side` is not "buy" or "sell", or `notional` is not a number greater than zero. Blocked.
2. **sell orders**: allowed with reason "ok" if `notional` is at most the position held in that symbol
   (positions of a missing symbol are 0); otherwise blocked with **exceeds_position**. A sell is never
   blocked for any other reason, even when the account is halted or near the floor, because the guard must
   never stop the account from reducing risk.
3. **halted**: a buy while `state["halted"]` is true. Blocked.
4. **daily_guard**: a buy when the loss so far today, `day_start_equity - equity`, has reached 60% of the daily cap
   in dollars: `loss >= 0.6 * daily_cap * initial_balance`. Blocked.
5. **floor_room**: a buy when the room above the floor is less than 25% of the floor amount. The floor amount
   is `floor * initial_balance`. The floor level is `initial_balance - floor_amount` for a static floor, and
   `high_water - floor_amount` for a trailing floor. The room is `equity - floor_level`. Blocked when
   `room < 0.25 * floor_amount`.
6. **gross_limit**: a buy when the total notional after the order, `sum(positions.values()) + notional`, would
   exceed `max_gross * initial_balance`. Blocked.
7. **small_cap_limit**: a buy of a low-cap symbol when the position in that symbol after the order,
   `held + notional`, would exceed `small_cap_limit * initial_balance`. Blocked.
8. Otherwise allowed, reason **ok**.

Comparisons are in dollars with a tolerance of 1e-6 that favours the stated outcome: a loss within 1e-6 of
the guard level counts as reaching it; a room within 1e-6 of the minimum is not less than it; a total within
1e-6 of a limit does not exceed it.

## Public examples

`dev/check_examples.py` runs a few worked cases (different numbers from the hidden suite):

```
.venv/bin/python agents/rules-guard/dev/check_examples.py
```

The hidden suite scores decision accuracy, reason accuracy, unsafe allows (an order the rules block that your
guard allows; none are tolerated) and crashes, on a few hundred states, boundary cases included.
