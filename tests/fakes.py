"""Offline stand-ins for HTTP and synthetic market data, used by the data, feature and research tests."""

# Test doubles mimic just the interface they replace.
# pylint: disable=too-few-public-methods

import hashlib
import io
import json
import zipfile

import numpy as np
import pandas as pd

from lab.data.store import AVAILABLE_AT, EVENT_TIME, utc


class FakeResponse:
    """Context-managed response body, like urlopen's."""

    def __init__(self, body: bytes):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.body


class Body:
    """An HTTP error body; with no data, reading it fails like a dropped connection."""

    def __init__(self, data=None):
        self.data = data

    def read(self, *_args):
        if self.data is None:
            raise OSError("connection reset")
        return self.data

    def close(self):
        """HTTPError closes its body when garbage-collected."""


class FakeOpener:
    """Replays outcomes in order: bytes are returned, exceptions are raised."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append((request, timeout))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return FakeResponse(outcome)


class FakeClient:
    """Routes get/get_json calls to a function of (url, params)."""

    def __init__(self, route):
        self.route = route
        self.calls = []

    def get(self, url, params=None, _headers=None):
        self.calls.append((url, params))
        body = self.route(url, params)
        return body if isinstance(body, bytes) else json.dumps(body).encode()

    def get_json(self, url, params=None, _headers=None):
        return json.loads(self.get(url, params))


def make_zip(text: str, names=("data.csv",)) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for name in names:
            zf.writestr(name, text)
    return buffer.getvalue()


def archive_routes(files: dict):
    """Serve {path: zip bytes} plus matching .CHECKSUM files, like data.binance.vision."""

    def route(url, _params):
        for path, body in files.items():
            if url.endswith(path):
                return body
            if url.endswith(f"{path}.CHECKSUM"):
                return f"{hashlib.sha256(body).hexdigest()}  {path.rsplit('/', 1)[-1]}".encode()
        raise AssertionError(f"unexpected url {url}")

    return route


def random_bars(n=1500, seed=7, start="2026-03-01T00:00Z", freq="1h"):
    """Trending, volatile bars with gaps, so every detector fires many times."""
    rng = np.random.default_rng(seed)
    steps = rng.standard_t(df=3, size=n) * 0.8 + np.sin(np.arange(n) / 90) * 0.3
    close = 100 + np.cumsum(steps)
    open_ = np.concatenate(([100.0], close[:-1])) + rng.normal(0, 0.3, n)
    high = np.maximum(open_, close) + rng.exponential(0.6, n)
    low = np.minimum(open_, close) - rng.exponential(0.6, n)
    event = utc(pd.date_range(start, periods=n, freq=freq))
    return pd.DataFrame(
        {
            EVENT_TIME: event,
            AVAILABLE_AT: event + pd.Timedelta(freq),
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": rng.uniform(1, 5, n),
        }
    )
