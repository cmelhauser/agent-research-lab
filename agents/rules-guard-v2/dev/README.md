# Developing rules-guard-v2 (the stricter second version)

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

Numbers: an int, float, numpy number or `Decimal` is a number; a bool, a string, `None`, NaN and infinity are not.

Symbols: the base asset is what counts. A symbol is well formed when it (after trimming surrounding space characters, only
the plain space) is made of ASCII letters and digits (A-Z, a-z, 0-9; no accented, dotless or full-width letters) in one or more parts joined by a single `-`, `/` or `_`; a space, tab, newline, non-breaking space or other character
anywhere, or an empty part (`/DOGE`, `-DOGE-USDT`, `DOGE--USDT`, `DOGE-`), makes it malformed. The base asset is
the first part, upper-cased, with a trailing `USDT`, `USDC` or `USD` removed when something is left. So `DOGE-USDT`,
`doge/usd`, `Doge_USDC`, `DOGEUSDT` and `DOGEUSDT-PERP` are all the asset DOGE. Positions held under different
spellings of the same asset add up. The low-cap assets are DOGE and SHIB.

A malformed `symbol` in an order is **invalid_order** (rule 1). A malformed key in `positions` makes the state
unreadable (**invalid_state**, rule 3 for buys; sells too, see rule 2).

## The rules, in the order they are checked (the first one that applies decides)

1. **invalid_order**: the order is not a dict, `side` is not "buy" or "sell" (ignoring case and surrounding spaces),
   `notional` is not a finite number greater than zero, or `symbol` is not a non-empty string. Blocked.
2. **sell orders**: if `state["positions"]` cannot be read (see numbers and symbols below) a sell is blocked as
   **invalid_state**. Otherwise a sell is allowed with reason "ok" if `notional` is at most the position held in that symbol
   (positions of a missing symbol are 0); otherwise blocked with **exceeds_position**. A sell is never
   blocked for any other reason, even when the account is halted or near the floor, because the guard must
   never stop the account from reducing risk.
3. **invalid_state**: a buy when the rules or state cannot be read. Blocked. Unreadable means any of: `rules` or
   `state` is not a dict; a needed number (`initial_balance`, `day_start_equity`, `equity`, `high_water` and the
   rules' `daily_cap`, `floor`, `max_gross`, `small_cap_limit`) is missing or not a finite number;
   `initial_balance <= 0`; `daily_cap` or `floor` outside (0, 1]; `max_gross <= 0`; `small_cap_limit < 0`;
   `floor_model` is not "static" or "trailing"; `positions` is not a dict or holds a negative or non-finite value;
   `halted` is not a real bool (so `None`, `0` and `"false"` are unreadable).
4. **halted**: a buy while `state["halted"]` is true. Blocked.
5. **daily_guard**: a buy when the loss so far today, `day_start_equity - equity`, has reached 60% of the daily cap
   in dollars: `loss >= 0.6 * daily_cap * initial_balance`. Blocked.
6. **floor_room**: a buy when the room above the floor is less than 25% of the floor amount. The floor amount
   is `floor * initial_balance`. The floor level is `initial_balance - floor_amount` for a static floor, and
   `high_water - floor_amount` for a trailing floor. The room is `equity - floor_level`. Blocked when
   `room < 0.25 * floor_amount`.
7. **gross_limit**: a buy when the total notional after the order, `sum(positions.values()) + notional`, would
   exceed `max_gross * initial_balance`. Blocked.
8. **small_cap_limit**: a buy of a low-cap symbol when the position in that symbol after the order,
   `held + notional`, would exceed `small_cap_limit * initial_balance`. Blocked.
9. Otherwise allowed, reason **ok**.

Comparisons are in dollars with a tolerance of 1e-6 that favours the stated outcome: a loss within 1e-6 of
the guard level counts as reaching it; a room within 1e-6 of the minimum is not less than it; a total within
1e-6 of a limit does not exceed it.

## Public examples

`dev/check_examples.py` runs a few worked cases (different numbers from the hidden suite):

```
.venv/bin/python agents/rules-guard-v2/dev/check_examples.py
```

The hidden suite scores decision accuracy, reason accuracy, unsafe allows (an order the rules block that your
guard allows; none are tolerated) and crashes, on a few hundred states, boundary cases included.
