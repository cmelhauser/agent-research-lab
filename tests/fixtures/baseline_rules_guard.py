"""Baseline rules-guard: only the cheapest checks. The builder implements the rest from dev/README.md."""


def check(rules: dict, state: dict, order: dict) -> dict:  # pylint: disable=unused-argument
    """Return {"allowed": bool, "reason": str} for one proposed order."""
    if order.get("notional", 0) <= 0:
        return {"allowed": False, "reason": "invalid_order"}
    if state.get("halted"):
        return {"allowed": False, "reason": "halted"}
    return {"allowed": True, "reason": "ok"}
