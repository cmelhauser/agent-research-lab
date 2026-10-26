"""Small HTTP client with retries, backoff, throttling, and secret-safe errors."""

from __future__ import annotations

import json
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from http.client import HTTPException, IncompleteRead
from importlib.metadata import PackageNotFoundError, version
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from lab.errors import DataError

RETRY_STATUS = {429, 500, 502, 503, 504}
ERROR_BODY_CHARS = 300
MAX_RETRY_AFTER_S = 60.0  # a server asking for longer is not waited for; the next scheduled run tries again
TRANSIENT = (URLError, TimeoutError, IncompleteRead, ConnectionError, HTTPException, ssl.SSLError)


def _describe(error: Exception, params: dict | None) -> str:
    """Error summary including the start of an HTTP error body (APIs explain 4xx there).

    Every query-parameter value is redacted from the body, since some APIs echo
    the request (and so an API key) back in their errors.
    """
    if not isinstance(error, HTTPError):
        return str(error)
    try:
        body = error.read().decode("utf-8", "replace")[:ERROR_BODY_CHARS]
    except (OSError, AttributeError):
        body = ""
    for value in (params or {}).values():
        if len(str(value)) >= 4:
            body = body.replace(str(value), "<redacted>")
    return f"HTTP {error.code}" + (f": {body.strip()}" if body.strip() else "")


def package_version() -> str:
    """The installed package's version for the User-Agent, or "0" when it is not installed."""
    try:
        return version("agent-research-lab")
    except PackageNotFoundError:
        return "0"


@dataclass
class HttpClient:
    """GET with retries on 429/5xx, network errors and truncated bodies.

    Error messages name the URL without its query string, so API keys passed
    as parameters never end up in logs.
    """

    opener: Callable = urlopen
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    retries: int = 4
    backoff_s: float = 1.0
    timeout_s: float = 30.0
    min_interval_s: float = 0.0
    user_agent: str = field(default_factory=lambda: f"agent-research-lab/{package_version()}")
    _last_request: float | None = field(default=None, init=False, repr=False)

    def _throttle(self) -> None:
        """Sleep long enough to keep the minimum interval between requests."""
        if self._last_request is not None and self.min_interval_s > 0:
            wait = self.min_interval_s - (self.clock() - self._last_request)
            if wait > 0:
                self.sleep(wait)
        self._last_request = self.clock()

    def get(self, url: str, params: dict | None = None, headers: dict | None = None) -> bytes:
        """Fetch a URL and return the body, retrying transient failures."""
        full = f"{url}?{urlencode(params)}" if params else url
        request = Request(full, headers={"User-Agent": self.user_agent, **(headers or {})})
        attempt = 0
        while True:
            self._throttle()
            try:
                with self.opener(request, timeout=self.timeout_s) as response:
                    return response.read()
            except TRANSIENT as e:  # HTTPError is a URLError
                delay = self._retry_delay(e, attempt)
                if delay is None:
                    raise DataError(f"GET {url}: {_describe(e, params)}") from e
            self.sleep(delay)
            attempt += 1

    def _retry_delay(self, error: Exception, attempt: int) -> float | None:
        """Seconds to wait before retrying, or None if the error is final."""
        if attempt >= self.retries:
            return None
        if isinstance(error, HTTPError):
            if error.code not in RETRY_STATUS:
                return None
            retry_after = error.headers.get("Retry-After", "") if error.headers else ""
            if retry_after.isdigit():
                return min(float(retry_after), MAX_RETRY_AFTER_S)
        return self.backoff_s * 2**attempt

    def get_json(self, url: str, params: dict | None = None, headers: dict | None = None):
        """Fetch and decode a JSON body."""
        body = self.get(url, params, headers)
        try:
            return json.loads(body)
        except json.JSONDecodeError as e:
            raise DataError(f"GET {url}: response is not JSON") from e
