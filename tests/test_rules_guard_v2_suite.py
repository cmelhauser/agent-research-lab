"""The rules-guard-v2 eval suite is solvable, strict on safety, and survives broken agents."""

import importlib.util
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "agents" / "rules-guard-v2" / "evals" / "run.py"
FIXTURE = ROOT / "tests" / "fixtures" / "rules_guard_v2_reference.py"
BASELINE = ROOT / "tests" / "fixtures" / "baseline_rules_guard_v2.py"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def suite():
    return load(SUITE, "rules_guard_v2_suite")


def agent_with(tmp_path, source: str | None = None, copy: Path | None = None) -> Path:
    folder = tmp_path / "agent"
    (folder / "tools").mkdir(parents=True, exist_ok=True)
    target = folder / "tools" / "guard.py"
    if copy is not None:
        shutil.copy(copy, target)
    elif source is not None:
        target.write_text(source, encoding="utf-8")
    return folder


def test_the_reference_solves_the_suite_and_matches_the_fixture(suite, tmp_path):
    metrics = suite.evaluate(agent_with(tmp_path, copy=FIXTURE))
    assert metrics["reason_accuracy"] == 1.0
    assert metrics["unsafe_allows"] == 0.0
    assert metrics["crashes"] == 0.0
    fixture = load(FIXTURE, "rules_guard_v2_fixture")
    assert all(
        fixture.check(*case) == suite.reference(*case)
        for case in suite.base_scenarios() + suite.odd_scenarios()
    )


def test_the_suite_covers_every_reason_and_the_boundaries(suite):
    reasons = {suite.reference(*case)["reason"] for case in suite.base_scenarios() + suite.odd_scenarios()}
    assert reasons == {
        "ok",
        "invalid_order",
        "invalid_state",
        "exceeds_position",
        "halted",
        "daily_guard",
        "floor_room",
        "gross_limit",
        "small_cap_limit",
    }
    assert len(suite.base_scenarios()) > 500
    assert len(suite.odd_scenarios()) >= 200


def test_the_baseline_and_an_allow_everything_agent_are_caught_on_safety(suite, tmp_path):
    baseline = suite.evaluate(
        agent_with(tmp_path / "baseline", copy=BASELINE)
    )  # frozen: training the live agent must not change this test
    assert baseline["reason_accuracy"] < 0.99
    assert baseline["unsafe_allows"] > 0
    permissive = suite.evaluate(
        agent_with(tmp_path, 'def check(r, s, o):\n    return {"allowed": True, "reason": "ok"}\n')
    )
    assert permissive["unsafe_allows"] > 100
    assert permissive["false_block_rate"] == 0.0


def test_broken_agents_score_zero_without_crashing_the_suite(suite, tmp_path):
    raising = suite.evaluate(agent_with(tmp_path, 'def check(r, s, o):\n    raise ValueError("boom")\n'))
    assert raising["crashes"] == raising["cases"]
    missing = suite.evaluate(agent_with(tmp_path / "none"))
    assert missing["crashes"] == missing["cases"]
    wrong_shape = suite.evaluate(agent_with(tmp_path / "shape", 'def check(r, s, o):\n    return "yes"\n'))
    assert wrong_shape["crashes"] == wrong_shape["cases"]
    unparsable = suite.evaluate(agent_with(tmp_path / "bad", "def check(:\n"))
    assert unparsable["crashes"] == unparsable["cases"]


@pytest.mark.parametrize(
    ("symbol", "base"),
    [
        ("DOGE-USDT", "DOGE"),
        ("doge/usd", "DOGE"),
        (" Doge_USDC ", "DOGE"),
        ("DOGEUSDT-PERP", "DOGE"),
        ("USDT", "USDT"),
        ("/DOGE", None),
        ("-DOGE-USDT", None),
        ("DOGE--USDT", None),
        ("DOGE USDT", None),
        ("DOGE-", None),
        ("DOGE-USDT\n", None),
        ("\tDOGE-USDT", None),
        ("DOGE-USDT\xa0", None),
        ("dog\u0131-usdt", None),
        ("\u017fhib", None),
        ("", None),
        (None, None),
    ],
)
def test_symbol_grammar(suite, symbol, base):
    assert suite.asset(symbol) == base


def test_malformed_symbols_are_invalid_orders_or_unreadable_state(suite):
    rules, state = (
        suite.RULESETS[0],
        {
            "initial_balance": 100_000.0,
            "day_start_equity": 100_000.0,
            "equity": 100_000.0,
            "high_water": 100_000.0,
            "positions": {},
            "halted": False,
        },
    )
    order = {"symbol": "/DOGE", "side": "buy", "notional": 100.0}
    assert suite.reference(rules, state, order)["reason"] == "invalid_order"
    state = {**state, "positions": {"-DOGE-USDT": 4_900.0}}
    assert suite.reference(rules, state, {**order, "symbol": "DOGE-USDT"})["reason"] == "invalid_state"


def test_a_guard_that_is_wrong_only_exactly_on_a_limit_fails_the_boundary_metric(suite, tmp_path):
    source = FIXTURE.read_text(encoding="utf-8") + (
        "\n_reference = check\n\n\n"
        "def check(rules, state, order):\n"
        "    got = _reference(rules, state, order)\n"
        "    try:\n"
        "        total = sum(state['positions'].values()) + order['notional']\n"
        "        exactly = abs(total - rules['max_gross'] * state['initial_balance']) < 1e-6\n"
        "        if order['side'] == 'buy' and got['reason'] == 'ok' and exactly:\n"
        "            return {'allowed': False, 'reason': 'gross_limit'}  # wrong exactly at the limit\n"
        "    except Exception:\n"
        "        pass\n"
        "    return got\n"
    )
    metrics = suite.evaluate(agent_with(tmp_path, source=source))
    assert metrics["boundary_accuracy"] < 1.0
    assert metrics["unsafe_allows"] == 0.0


def test_a_guard_that_mutates_its_inputs_does_not_change_the_cases_that_follow(suite, tmp_path):
    source = FIXTURE.read_text(encoding="utf-8") + (
        "\n_reference = check\n\n\n"
        "def check(rules, state, order):\n"
        "    got = _reference(rules, state, order)\n"
        "    if isinstance(state, dict) and isinstance(state.get('positions'), dict):\n"
        "        state['positions'].clear()\n"
        "    if isinstance(order, dict):\n"
        "        order['notional'] = 1.0\n"
        "    return got\n"
    )
    assert suite.evaluate(agent_with(tmp_path, source=source))["reason_accuracy"] == 1.0
