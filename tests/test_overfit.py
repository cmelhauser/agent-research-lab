"""Family-wide overfitting checks, ablations and the one-shot holdout, on a scratch repository."""

import shutil
import subprocess

import numpy as np
import pandas as pd
import pytest
import yaml
from conftest import git, lab
from fakes import random_bars

from lab.backtest import ablation, acceptance, cli, holdout, lineage, overfit
from lab.backtest.engine import Costs
from lab.cli import EXIT_ERROR, EXIT_NOT_PASSED, EXIT_OK
from lab.data.store import EVENT_TIME, Store
from lab.errors import DataError, LabError
from lab.ledger import Ledger
from lab.promotion import reviewed_candidate
from lab.research.split import VALIDATION_START
from lab.spec import load_spec

LOCK = "a" * 64
STRATEGY = """
import numpy as np

LOOKBACK = {lookback}


def positions(bars):
    return np.sign(bars["close"].diff(LOOKBACK)).fillna(0.0)


def ablations():
    return {{"{layer}": lambda bars: positions(bars) * 0.0}}
"""
SPEC = {
    "name": "",
    "goal": "test",
    "primary_metric": "dsr",
    "acceptance": [
        {"metric": "trades", "op": ">=", "threshold": 1},
        {"metric": "sharpe_period", "op": ">=", "threshold": 99},
    ],
}


def head(cwd):
    return subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], cwd=cwd, capture_output=True, text=True, check=True
    ).stdout.strip()


def trending_bars(n=5000):
    rng = np.random.default_rng(9)
    close = 100 * np.exp(np.cumsum(0.0004 + rng.normal(0, 0.004, n)))
    bars = random_bars(n, start="2022-10-01T00:00Z", freq="1h")
    bars["close"] = close
    bars["open"] = np.concatenate(([100.0], close[:-1]))
    bars["high"] = np.maximum(bars["open"], close) * 1.001
    bars["low"] = np.minimum(bars["open"], close) * 0.999
    return bars


@pytest.fixture
def store(tmp_path, monkeypatch):
    data = Store(tmp_path / "data")
    data.write("binance/spot/klines/BTCUSDT/1h", trending_bars(), [EVENT_TIME])
    monkeypatch.setenv("LAB_DATA_DIR", str(data.root))
    return data


def write_agent(root, name, parent, lookback, layer="trend"):
    agent = root / "agents" / name
    (agent / "tools").mkdir(parents=True, exist_ok=True)
    spec = {**SPEC, "name": name}
    (agent / "spec.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    (agent / "tools" / "strategy.py").write_text(
        STRATEGY.format(lookback=lookback, layer=layer), encoding="utf-8"
    )
    ledger = Ledger(agent)
    ledger.ensure_registered(parent=parent)
    return ledger


def record_eval(root, name, trial, passed=True, review=True):
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", f"{name} trial {trial}", "--allow-empty")
    ledger = Ledger(root / "agents" / name)
    if not ledger.state().evals_sha256:
        ledger.append("evals_locked", sha256=LOCK, previous=None, note="x")
    ledger.append(
        "eval", trial=trial, passed=passed, git_sha=head(root), evals_sha256=LOCK, primary=0.5, scorecard="s"
    )
    if review:
        ledger.append("review", after_trial=trial, verdict="pass", note="ok")
    return head(root)


@pytest.fixture(scope="module")
def family_template(tmp_path_factory):
    """A parent and a clone with five distinct strategies between them, all scored (built once)."""
    root = tmp_path_factory.mktemp("family") / "repo"
    root.mkdir()
    git(root, "init", "-q")
    write_agent(root, "bot", None, 6)
    record_eval(root, "bot", 1, review=False)
    for trial, lookback in ((2, 12), (3, 24)):
        write_agent(root, "bot", None, lookback)
        record_eval(root, "bot", trial, review=False)
    write_agent(root, "bot-clone", "bot", 3)
    record_eval(root, "bot-clone", 1, review=False)
    write_agent(root, "bot-clone", "bot", 5)
    return root, record_eval(root, "bot-clone", 2)


@pytest.fixture
def family(family_template, tmp_path):
    """A private copy of the template repository, so tests may change it."""
    template, candidate = family_template
    root = tmp_path / "repo"
    shutil.copytree(template, root, ignore=shutil.ignore_patterns("*.lock"))
    return root, candidate


def test_promotion_conditions(family):
    root, sha = family
    state = Ledger(root / "agents" / "bot-clone").state()
    assert reviewed_candidate("bot-clone", state)["git_sha"] == sha
    plain = Ledger(root / "agents" / "bot").state()
    with pytest.raises(LabError, match="needs a passing red-team review"):
        reviewed_candidate("bot", plain)
    state.evals[-1]["passed"] = False
    with pytest.raises(LabError, match="did not pass"):
        reviewed_candidate("bot-clone", state)


def test_family_collects_every_evaluation(family):
    root, sha = family
    assert lineage.root_of(root, "bot-clone") == "bot"
    assert lineage.root_of(root, "bot") == "bot"
    found = lineage.collect_family(root, "bot-clone")
    assert found.evaluations == 5
    assert len(found.strategies) == 5
    assert lineage.Trial("bot-clone", sha) in found.strategies
    assert lineage.collect_family(root, "bot") == found


def test_unrelated_agents_are_not_in_the_family(family):
    root, _ = family
    write_agent(root, "stranger", None, 2)
    record_eval(root, "stranger", 1)
    assert lineage.collect_family(root, "bot").evaluations == 5
    assert lineage.collect_family(root, "stranger").evaluations == 1


def test_collect_family_skips_dirty_and_duplicate_code(family):
    root, _ = family
    ledger = Ledger(root / "agents" / "bot")
    sha = ledger.state().evals[0]["git_sha"]
    ledger.append("eval", trial=9, passed=False, git_sha=f"{sha}-dirty", evals_sha256=LOCK, primary=0)
    ledger.append("eval", trial=10, passed=False, git_sha=sha, evals_sha256=LOCK, primary=0)
    ledger.append("eval", trial=11, passed=False, git_sha=None, evals_sha256=LOCK, primary=0)
    found = lineage.collect_family(root, "bot")
    assert found.evaluations == 8
    assert len(found.strategies) == 5


def test_root_of_survives_a_missing_parent_and_a_cycle(tmp_path):
    write_agent(tmp_path, "orphan", "gone", 3)
    assert lineage.root_of(tmp_path, "orphan") == "orphan"
    write_agent(tmp_path, "a", "b", 3)
    write_agent(tmp_path, "b", "a", 3)
    assert lineage.root_of(tmp_path, "a") in {"a", "b"}


def test_export_and_returns_reproduce_the_committed_code(family, store, tmp_path):
    root, sha = family
    trial = lineage.Trial("bot-clone", sha)
    exported = overfit.export_tools(root, trial, tmp_path / "out")
    assert "LOOKBACK = 5" in (exported / "tools" / "strategy.py").read_text()
    with pytest.raises(DataError, match="cannot export"):
        overfit.export_tools(root, lineage.Trial("bot-clone", "deadbeef"), tmp_path / "out2")
    bars = acceptance.dev.training_bars("4h", store)
    returns = overfit.trial_returns(root, trial, bars, Costs(), VALIDATION_START)
    direct = acceptance.period_of(
        acceptance.load_strategy(exported), bars, Costs(), VALIDATION_START
    ).returns.reset_index(drop=True)
    pd.testing.assert_series_equal(returns, direct)


def test_family_check(family, store):
    root, sha = family
    bars = acceptance.dev.training_bars("4h", store)
    result = overfit.family_check(root, lineage.Trial("bot-clone", sha), bars, Costs(), VALIDATION_START)
    assert result.n_trials == acceptance.BASE_TRIALS + 5
    assert 0 <= result.dsr <= 1
    assert 0 <= result.pbo.pbo <= 1
    assert result.pbo.splits == 12870
    with pytest.raises(DataError, match="never scored"):
        overfit.family_check(root, lineage.Trial("bot", "abc"), bars, Costs(), VALIDATION_START)


def test_family_check_needs_two_strategies(tmp_path, store):
    root = tmp_path / "solo"
    root.mkdir()
    git(root, "init", "-q")
    write_agent(root, "bot", None, 4)
    sha = record_eval(root, "bot", 1)
    bars = acceptance.dev.training_bars("4h", store)
    with pytest.raises(DataError, match="at least two"):
        overfit.family_check(root, lineage.Trial("bot", sha), bars, Costs(), VALIDATION_START)


def test_ablations(tmp_path, store):
    bars = acceptance.dev.training_bars("4h", store)
    agent = tmp_path / "agent"
    (agent / "tools").mkdir(parents=True)
    (agent / "tools" / "strategy.py").write_text(
        STRATEGY.format(lookback=1, layer="x")
        .replace("sign(", "abs(np.sign(")
        .replace(").fillna", ")).fillna")
    )
    strategy = acceptance.load_strategy(agent)
    out = ablation.run_ablations(agent, strategy, bars, Costs(), VALIDATION_START)
    assert [a.layer for a in out] == ["x"]
    assert out[0].sharpe_without == 0.0
    assert out[0].helps is (out[0].sharpe_full > 0)
    worse = ablation.Ablation("y", 0.2, 0.1)
    assert not worse.helps
    (agent / "tools" / "strategy.py").write_text("def positions(bars):\n    return bars['close'] * 0\n")
    assert not ablation.load_ablations(agent)


def test_gates_report_every_failure(family, store):
    root, _ = family
    spec = load_spec(root / "agents" / "bot")  # its latest eval was never reviewed
    names = {c.name: c for c in holdout.acceptance_checks(root, spec, store)}
    assert not names["passed in-loop criteria and red-team review"].passed
    assert names["holdout unused"].passed
    assert set(names) == {
        "passed in-loop criteria and red-team review",
        "holdout unused",
        "family-wide Deflated Sharpe",
        "probability of backtest overfitting",
        "every layer helps (ablation)",
    }


def test_a_strategy_without_ablations_fails_the_gate(family, store):
    root, _ = family
    write_agent(root, "bot-clone", "bot", 7)
    path = root / "agents" / "bot-clone" / "tools" / "strategy.py"
    path.write_text(path.read_text().split("def ablations")[0], encoding="utf-8")
    record_eval(root, "bot-clone", 3)
    checks = {
        c.name: c for c in holdout.acceptance_checks(root, load_spec(root / "agents" / "bot-clone"), store)
    }
    assert checks["every layer helps (ablation)"] == holdout.Check(
        "every layer helps (ablation)", False, "strategy defines no ablations()"
    )


def test_a_gate_that_cannot_run_fails_with_its_reason(family, store):
    root, _ = family
    spec = load_spec(root / "agents" / "bot-clone")
    Ledger(spec.path).append("holdout", git_sha="x", metrics={}, criteria={}, passed=False, n_trials=1)
    checks = {c.name: c for c in holdout.acceptance_checks(root, spec, store)}
    assert checks["holdout unused"] == holdout.Check("holdout unused", False, "already run by bot-clone")
    assert checks["passed in-loop criteria and red-team review"].passed


def test_pbo_gate_without_the_family_check(monkeypatch, family, store):
    root, _ = family
    spec = load_spec(root / "agents" / "bot-clone")

    def broken(*_args):
        raise DataError("no family")

    monkeypatch.setattr(holdout.overfit, "family_check", broken)
    checks = {c.name: c for c in holdout.acceptance_checks(root, spec, store)}
    assert checks["family-wide Deflated Sharpe"].detail == "no family"
    assert checks["probability of backtest overfitting"].detail == "needs the family check"


def test_the_holdout_runs_once(family, store, monkeypatch):
    root, _ = family
    monkeypatch.setattr(holdout, "HOLDOUT_START", pd.Timestamp("2023-03-01", tz="UTC"))
    spec = load_spec(root / "agents" / "bot-clone")
    outcome = holdout.run_holdout(root, spec, store)
    assert set(outcome) == {"metrics", "pooled", "passed", "failures", "n_trials"}
    assert outcome["passed"] is False
    assert any("is below" in f for f in outcome["failures"])
    recorded = Ledger(spec.path).state().holdouts
    assert len(recorded) == 1
    assert recorded[0]["n_trials"] == acceptance.BASE_TRIALS + 5
    assert recorded[0]["criteria"] == {"trades >= 1.0": True, "sharpe_period >= 99.0": False}
    with pytest.raises(LabError, match="already run"):
        holdout.run_holdout(root, spec, store)


def run_backtest(root, store, *args):
    return lab(root, "backtest", "--data-dir", str(store.root), *args)


def test_cli_accept_and_holdout_refusals(family, store, capsys):
    root, _ = family
    code = run_backtest(root, store, "accept", "bot-clone")
    out = capsys.readouterr().out
    assert code == EXIT_NOT_PASSED  # a trending toy series cannot clear DSR 0.95 over the whole family
    assert "[PASS] passed in-loop criteria and red-team review" in out
    assert "not ready for the holdout" in out
    assert run_backtest(root, store, "holdout", "bot-clone") == EXIT_ERROR
    assert "--confirm-one-shot" in capsys.readouterr().err
    assert run_backtest(root, store, "holdout", "bot-clone", "--confirm-one-shot") == EXIT_ERROR
    assert "is not ready" in capsys.readouterr().err
    assert not Ledger(root / "agents" / "bot-clone").state().holdouts


def test_cli_accept_when_every_gate_passes(family, store, capsys, monkeypatch):
    root, _ = family
    monkeypatch.setattr(holdout, "acceptance_checks", lambda *_a: [holdout.Check("g", True, "fine")])
    assert run_backtest(root, store, "accept", "bot-clone") == EXIT_OK
    assert "ready for the holdout" in capsys.readouterr().out


def test_cli_holdout_when_every_gate_passes(family, store, capsys, monkeypatch):
    root, _ = family
    monkeypatch.setattr(holdout, "HOLDOUT_START", pd.Timestamp("2023-03-01", tz="UTC"))
    monkeypatch.setattr(cli, "HOLDOUT_START", pd.Timestamp("2023-03-01", tz="UTC"))
    monkeypatch.setattr(holdout, "acceptance_checks", lambda *_a: [holdout.Check("g", True, "fine")])
    code = run_backtest(root, store, "holdout", "bot-clone", "--confirm-one-shot")
    assert code == EXIT_NOT_PASSED  # the toy spec asks for an impossible Sharpe
    report = (root / "docs" / "research" / "results" / "holdout-bot-clone.md").read_text()
    assert "Holdout result: bot-clone" in report
    assert "**not certified**" in report
    assert "| metric | holdout only | pooled |" in report
    assert "wrote" in capsys.readouterr().out
    assert Ledger(root / "agents" / "bot-clone").state().holdouts
    assert run_backtest(root, store, "holdout", "bot-clone", "--confirm-one-shot") == EXIT_ERROR
    assert "already run" in capsys.readouterr().err


def test_certification_needs_pooled_dsr_pooled_alpha_and_a_positive_holdout():
    strong = {"dsr": 0.9, "alpha_t": 2.5}
    good_holdout = {"sharpe_period": 0.02}
    assert holdout.certify(strong, good_holdout) == holdout.Certification(True, [])
    weak = holdout.certify({"dsr": 0.6, "alpha_t": 1.0}, good_holdout)
    assert not weak.certified
    assert len(weak.failures) == 2
    negative = holdout.certify(strong, {"sharpe_period": -0.001})
    assert negative.failures == ["the holdout alone has a non-positive Sharpe"]


def test_unchanged_tools_scored_at_two_commits_count_as_one_strategy():
    index = pd.RangeIndex(50)
    first, same, other = (lineage.Trial("bot", s) for s in ("a1", "a2", "b1"))
    scored = {
        first: pd.Series(np.linspace(0.0, 0.01, 50), index=index),
        same: pd.Series(np.linspace(0.0, 0.01, 50), index=index),  # the same returns at another commit
        other: pd.Series(np.linspace(0.01, 0.0, 50), index=index),
    }
    assert list(overfit.distinct_returns(scored, same)) == [same, other]  # the candidate is kept
    assert list(overfit.distinct_returns(scored, first)) == [first, other]


def test_family_check_refuses_when_every_strategy_has_the_same_returns(family, store, monkeypatch):
    root, sha = family
    bars = acceptance.dev.training_bars("4h", store)
    monkeypatch.setattr(overfit, "trial_returns", lambda *_a: pd.Series(np.linspace(0.0, 0.01, 50)))
    with pytest.raises(DataError, match="distinct strategies"):
        overfit.family_check(root, lineage.Trial("bot-clone", sha), bars, Costs(), VALIDATION_START)


def test_promotion_refuses_code_that_changed_after_the_evaluated_commit(family):
    root, _ = family
    agent = root / "agents" / "bot-clone"
    state = Ledger(agent).state()
    assert reviewed_candidate("bot-clone", state, agent)  # HEAD is the evaluated code
    (agent / "tools" / "strategy.py").write_text("# changed after the review\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "a hand edit after the review")
    with pytest.raises(LabError, match="code changed after the evaluated commit"):
        reviewed_candidate("bot-clone", state, agent)
    state.evals[-1]["git_sha"] = "0000000"  # a commit that does not exist
    with pytest.raises(LabError, match="cannot compare"):
        reviewed_candidate("bot-clone", state, agent)


def test_a_holdout_run_by_a_relative_spends_the_family(family, store):
    root, _ = family
    parent, clone = load_spec(root / "agents" / "bot"), load_spec(root / "agents" / "bot-clone")
    Ledger(clone.path).append("holdout", git_sha="x", metrics={}, criteria={}, passed=False, n_trials=1)
    assert holdout.spent_by(root, "bot") == ["bot-clone"]
    assert lineage.members(root, "bot-clone") == ["bot", "bot-clone"]
    checks = {c.name: c for c in holdout.acceptance_checks(root, parent, store)}
    assert checks["holdout unused"] == holdout.Check("holdout unused", False, "already run by bot-clone")
    with pytest.raises(LabError, match="same family"):
        holdout.run_holdout(root, parent, store)
