"""HTTP client: retries, backoff, throttling, and secret-safe errors."""

import ssl
from http.client import BadStatusLine, IncompleteRead
from urllib.error import HTTPError, URLError

import pytest
from fakes import Body, FakeOpener

from lab.data import http
from lab.data.http import HttpClient
from lab.errors import DataError


def client(opener, **kwargs):
    sleeps = []
    c = HttpClient(opener=opener, sleep=sleeps.append, **kwargs)
    return c, sleeps


def http_error(code, headers=None):
    return HTTPError("https://x.test/p", code, "err", headers, None)


def test_get_builds_request():
    opener = FakeOpener(b"ok")
    c, sleeps = client(opener, timeout_s=5)
    assert c.get("https://x.test/p", {"a": 1}, {"X-Key": "v"}) == b"ok"
    request, timeout = opener.requests[0]
    assert request.full_url == "https://x.test/p?a=1"
    assert request.get_header("X-key") == "v"
    assert request.get_header("User-agent").startswith("agent-research-lab")
    assert timeout == 5
    assert not sleeps


def test_client_error_is_not_retried_and_hides_query():
    c, _ = client(FakeOpener(http_error(400)))
    with pytest.raises(DataError) as exc:
        c.get("https://x.test/p", {"api_key": "secret"})
    assert "HTTP 400" in str(exc.value)
    assert "secret" not in str(exc.value)


def test_error_body_is_shown_with_params_redacted():
    echo = b'{"error_message": "Bad Request. api_key=s3cr3tkey1 is not registered", "id": 7}'
    error = HTTPError("https://x.test/p", 400, "err", None, Body(echo))
    c, _ = client(FakeOpener(error))
    with pytest.raises(DataError) as exc:
        c.get("https://x.test/p", {"api_key": "s3cr3tkey1", "n": 7})
    message = str(exc.value)
    assert "is not registered" in message
    assert "s3cr3tkey1" not in message
    assert "<redacted>" in message
    assert '"id": 7' in message  # values shorter than 4 chars aren't redacted

    c, _ = client(FakeOpener(HTTPError("https://x.test/p", 404, "err", None, Body())))
    with pytest.raises(DataError, match=r"HTTP 404$"):
        c.get("https://x.test/p")


def test_retries_with_backoff_and_retry_after():
    opener = FakeOpener(http_error(503), http_error(429, {"Retry-After": "7"}), http_error(500), b"ok")
    c, sleeps = client(opener, backoff_s=1.0)
    assert c.get("https://x.test/p") == b"ok"
    assert sleeps == [1.0, 7.0, 4.0]


def test_gives_up_after_retries():
    c, sleeps = client(FakeOpener(*[http_error(502)] * 3), retries=2)
    with pytest.raises(DataError, match="HTTP 502"):
        c.get("https://x.test/p")
    assert len(sleeps) == 2


def test_network_errors_retry_then_fail():
    c, sleeps = client(FakeOpener(URLError("down"), TimeoutError("slow"), b"ok"), backoff_s=0.5)
    assert c.get("https://x.test/p") == b"ok"
    assert sleeps == [0.5, 1.0]
    c, _ = client(FakeOpener(URLError("down")), retries=0)
    with pytest.raises(DataError, match="down"):
        c.get("https://x.test/p")


def test_truncated_bodies_and_resets_are_retried():
    cut = IncompleteRead(b"abc", 100)
    c, sleeps = client(FakeOpener(cut, ConnectionResetError("reset"), b"ok"), backoff_s=0.5)
    assert c.get("https://x.test/p") == b"ok"
    assert sleeps == [0.5, 1.0]


def test_throttle():
    # Clock reads: request 1 sets; request 2 checks then sets; request 3 checks then sets.
    times = iter([0.0, 0.05, 0.2, 1.0, 1.0])
    c, sleeps = client(FakeOpener(b"a", b"b", b"c"), min_interval_s=0.2, clock=lambda: next(times))
    c.get("https://x.test/1")  # first request: no wait
    c.get("https://x.test/2")  # 0.05s later: waits the remaining 0.15s
    c.get("https://x.test/3")  # long after: no wait
    assert sleeps == [pytest.approx(0.15)]


def test_get_json():
    c, _ = client(FakeOpener(b'{"a": 1}', b"<html>"))
    assert c.get_json("https://x.test/p") == {"a": 1}
    with pytest.raises(DataError, match="not JSON"):
        c.get_json("https://x.test/p")


def test_user_agent_carries_the_installed_version_or_zero(monkeypatch):
    assert http.HttpClient().user_agent.startswith("agent-research-lab/")
    assert http.package_version() != "0"

    def missing(_name):
        raise http.PackageNotFoundError

    monkeypatch.setattr(http, "version", missing)
    assert http.package_version() == "0"


def test_a_long_retry_after_is_capped_and_tls_and_protocol_errors_are_retried():
    opener = FakeOpener(
        http_error(429, {"Retry-After": "3600"}), ssl.SSLError("eof"), BadStatusLine("x"), b"ok"
    )
    c, sleeps = client(opener, backoff_s=1.0)
    assert c.get("https://x.test/p") == b"ok"
    assert sleeps == [
        http.MAX_RETRY_AFTER_S,
        2.0,
        4.0,
    ]  # the server asked for an hour; we wait a minute at most
