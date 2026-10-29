"""Shared fixtures: a throwaway lab root containing a frozen copy of the hello-agent toy."""

import os
import shutil
import socket
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fakes import random_bars

from lab.cli import main
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store, utc

FIXTURES = Path(__file__).parent / "fixtures"
DAYS = 900


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Tests never touch the network: a forgotten fake client fails loudly instead of fetching."""

    def refuse(*_args, **_kwargs):
        raise RuntimeError("tests must not use the network; pass a fake HttpClient")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    # LAB_DATA_DIR points at the real store when a swarm worktree shares one; no test may reach it.
    # FRED_API_KEY, when exported in the shell, makes the dollar account refresh its index from FRED.
    for var in ("LAB_PLAN", "LAB_ENV", "LAB_ACTOR", "CLAUDE_CODE_REMOTE", "LAB_DATA_DIR", "FRED_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    # Git hooks export GIT_INDEX_FILE, GIT_DIR, etc. (`git commit -a` points
    # GIT_INDEX_FILE at a temporary index). If the scratch repos in these tests
    # inherited them, they would rewrite the real repository's index.
    for var in [v for v in os.environ if v.startswith("GIT_")]:
        monkeypatch.delenv(var)


@pytest.fixture
def lab_root(tmp_path):
    # The frozen fixture, not the live agents/hello-agent: training the live
    # agent must never change what these tests expect.
    shutil.copytree(
        FIXTURES / "hello-agent",
        tmp_path / "agents" / "hello-agent",
        ignore=shutil.ignore_patterns("__pycache__", "README.md"),
    )
    return tmp_path


@pytest.fixture
def agent_dir(lab_root):
    return lab_root / "agents" / "hello-agent"


def git(cwd, *args):
    """Run git with a fixed identity and no signing, so tests work anywhere."""
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Lab Test",
            "-c",
            "user.email=lab@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "maintenance.auto=false",  # background maintenance would race with copies of the repo
            "-c",
            "gc.auto=0",
            *args,
        ],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def git_lab(lab_root):
    """lab_root as a git repository with everything committed."""
    git(lab_root, "init", "-q")
    git(lab_root, "add", "-A")
    git(lab_root, "commit", "-q", "-m", "init")
    return lab_root


def fix_agent(agent_dir):
    """Stand in for a builder: replace the toy tool with a correct one."""
    shutil.copy(FIXTURES / "fixed_words_to_number.py", agent_dir / "tools" / "words_to_number.py")


def lab(root, *args):
    return main(["--root", str(root), *args])


def daily(values: dict, start="2023-01-01T00:00Z", lag_days=1):
    event = utc(pd.date_range(start, periods=len(next(iter(values.values()))), freq="D"))
    frame = pd.DataFrame(values)
    frame.insert(0, AVAILABLE_AT, event + pd.Timedelta(days=lag_days))
    frame.insert(0, EVENT_TIME, event)
    return frame


@pytest.fixture
def research_store(tmp_path):
    """BTC returns are driven by yesterday's change in `dollar`; every other series is noise."""
    rng = np.random.default_rng(3)
    dollar_chg = rng.normal(0, 0.01, DAYS)
    btc_ret = np.concatenate(([0.0], -0.8 * dollar_chg[:-1])) + rng.normal(0, 0.005, DAYS)
    st = Store(tmp_path)
    for name, freq in ("5m", "5min"), ("15m", "15min"), ("1h", "1h"):
        st.write(
            f"binance/spot/klines/BTCUSDT/{name}",
            random_bars(3000, start="2024-10-01T00:00Z", freq=freq),
            [EVENT_TIME],
        )
    close = 100 * np.exp(np.cumsum(btc_ret))
    candles = daily({"open": close, "high": close, "low": close, "close": close, "volume": np.ones(DAYS)})
    candles[AVAILABLE_AT] = candles[EVENT_TIME] + pd.Timedelta(days=1)
    st.write("coinbase/candles/BTC-USD/86400", candles, [EVENT_TIME])
    levels = {
        "DTWEXBGS": 100 * np.exp(np.cumsum(dollar_chg)),
        "NASDAQCOM": 100 * np.exp(np.cumsum(rng.normal(0, 0.01, DAYS))),
        "VIXCLS": 20 * np.exp(np.cumsum(rng.normal(0, 0.01, DAYS) * 0.2)),
        "DGS2": 3 + np.cumsum(rng.normal(0, 0.01, DAYS)) * 0.1,
        "DGS10": 4 + np.cumsum(rng.normal(0, 0.01, DAYS)) * 0.1,
    }
    for series, level in levels.items():
        st.write(f"fred/{series}", daily({"value": level}), [EVENT_TIME])
    supply = 1e11 * np.exp(np.cumsum(rng.normal(0, 0.001, DAYS)))
    st.write("defillama/stablecoins/total", daily({"supply_usd": supply}), [EVENT_TIME])
    return st


def agent_with_tool(live: Path, tmp_path: Path, tool_file: str, tool_source: Path | str) -> Path:
    """A copy of a live agent's suite with a chosen tool, so training the live agent can't change tests."""
    agent = tmp_path / live.name
    shutil.copytree(live / "evals", agent / "evals", ignore=shutil.ignore_patterns("__pycache__"))
    (agent / "tools").mkdir()
    target = agent / "tools" / tool_file
    if isinstance(tool_source, Path):
        shutil.copy(tool_source, target)
    else:
        target.write_text(tool_source, encoding="utf-8")
    return agent
