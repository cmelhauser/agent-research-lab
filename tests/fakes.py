"""Offline stand-ins for HTTP, used by the data-layer tests."""

# Test doubles mimic just the interface they replace.
# pylint: disable=too-few-public-methods

import hashlib
import io
import json
import zipfile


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
