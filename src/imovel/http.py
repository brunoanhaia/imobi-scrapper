"""HTTP client with per-host rate limiting and bounded retries."""

from __future__ import annotations

import random
import threading
import time
from urllib.parse import urlparse

import httpx2

from .bodylimit import BodyLimitExceeded, read_bounded, stream_with_redirects
from .config import Settings
from .netguard import PinnedTransport, guarded_event_hooks

RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}
BACKOFF_CAP_SECONDS = 15.0


class Throttle:
    """Per-host minimum interval with jitter, shared by HTTP and browser transports."""

    def __init__(self, interval_seconds: float) -> None:
        """Store the per-host interval, in seconds."""
        self.interval = interval_seconds
        self._last_hit: dict[str, float] = {}
        self._lock = threading.Lock()
        self._host_locks: dict[str, threading.Lock] = {}

    def _host_lock(self, host: str) -> threading.Lock:
        with self._lock:
            lock = self._host_locks.get(host)
            if lock is None:
                lock = threading.Lock()
                self._host_locks[host] = lock
            return lock

    def _delay(self) -> float:
        # Jitter keeps the rhythm from looking like a fixed-interval bot.
        return self.interval * random.uniform(0.9, 1.3)  # nosec B311 - jitter, not crypto

    def wait(self, url: str) -> None:
        host = urlparse(url).netloc
        delay = self._delay()
        with self._host_lock(host):
            with self._lock:
                last = self._last_hit.get(host)
            now = time.monotonic()
            if last is not None:
                remaining = delay - (now - last)
                if remaining > 0:
                    time.sleep(remaining)
            with self._lock:
                self._last_hit[host] = time.monotonic()

    def try_acquire(self, url: str) -> bool:
        """Reserve a host slot without sleeping; False means the caller should skip."""
        host = urlparse(url).netloc
        delay = self._delay()
        with self._host_lock(host):
            with self._lock:
                last = self._last_hit.get(host)
            now = time.monotonic()
            if last is not None and now - last < delay:
                return False
            with self._lock:
                self._last_hit[host] = now
            return True


class HttpError(RuntimeError):
    """Transport failure; ``status`` is set when the response itself was the problem."""

    def __init__(self, message: str, status: int | None = None) -> None:
        """Store the message and, when available, the HTTP status."""
        super().__init__(message)
        self.status = status


class HttpClient:
    """Thin wrapper around ``httpx2.Client`` that is polite by default."""

    # It sleeps ``rate_limit_seconds`` between requests to the same host, retries transient
    # failures with exponential backoff and does not retry WAF blocks (403/412/451), because
    # they only get worse.

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx2.BaseTransport | None = None,
        validate_outbound: bool = False,
    ) -> None:
        """Build the underlying client, the throttle and the counters.

        ``validate_outbound`` installs the SSRF guard on every request and redirect. It is
        enabled for listing-driven fetches; scrapers keep using admin-configured hosts.
        """
        self.settings = settings
        self._external_transport = transport
        self._validate_outbound = validate_outbound
        self._headers = {
            "User-Agent": settings.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
            "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.6",
        }
        client_transport = transport
        if client_transport is None and validate_outbound:
            client_transport = PinnedTransport()
        self._client = httpx2.Client(
            headers=self._headers,
            follow_redirects=False,
            timeout=settings.request_timeout,
            transport=client_transport,
            event_hooks=guarded_event_hooks() if validate_outbound else None,
        )
        self._throttle_client = Throttle(settings.rate_limit_seconds)
        self._probe_locks: dict[str, threading.Lock] = {}
        self._probe_locks_guard = threading.Lock()
        self.requests = 0
        self.failed = 0

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> HttpClient:
        """Return the client for ``with`` blocks."""
        return self

    def __exit__(self, *_exc: object) -> None:
        """Close the underlying HTTP client."""
        self.close()

    def _throttle(self, url: str) -> None:
        self._throttle_client.wait(url)

    def _read_response(
        self, response: httpx2.Response, method: str, url: str
    ) -> httpx2.Response:
        """Buffer a response only up to the configured cap and rebuild it."""
        max_bytes = int(getattr(self.settings, "max_response_bytes", 10 * 1024 * 1024))
        try:
            body = read_bounded(response, max_bytes)
        except BodyLimitExceeded:
            self.failed += 1
            raise HttpError(
                f"{method} {url} exceeded {max_bytes} bytes",
                status=response.status_code,
            ) from None
        headers = [
            (key, value)
            for key, value in response.headers.raw
            if key.lower() not in {b"content-encoding", b"content-length", b"transfer-encoding"}
        ]
        return httpx2.Response(
            response.status_code,
            headers=headers,
            content=body,
            request=response.request,
        )

    def _request(self, method: str, url: str, **kwargs: object) -> httpx2.Response:
        last_error: Exception | None = None
        for attempt in range(1, self.settings.max_retries + 1):
            self._throttle(url)
            self.requests += 1
            try:
                with stream_with_redirects(self._client, method, url, **kwargs) as response:
                    if response.status_code in RETRY_STATUS:
                        last_error = HttpError(
                            f"{method} {url} -> HTTP {response.status_code}",
                            status=response.status_code,
                        )
                    elif response.status_code >= 400:
                        # Fatal for this request: WAF block, missing page, bad payload.
                        self.failed += 1
                        raise HttpError(
                            f"{method} {url} -> HTTP {response.status_code}",
                            status=response.status_code,
                        )
                    else:
                        return self._read_response(response, method, url)
            except httpx2.HTTPError as exc:
                last_error = exc
            if attempt < self.settings.max_retries:
                time.sleep(min(2.0 ** attempt, BACKOFF_CAP_SECONDS))

        self.failed += 1
        raise HttpError(
            f"{method} {url} failed after {self.settings.max_retries} attempts",
            status=getattr(last_error, "status", None),
        ) from last_error

    def _status_request(self, url: str, client: httpx2.Client | None = None) -> int:
        self.requests += 1
        try:
            with stream_with_redirects(client or self._client, "GET", url) as response:
                status = response.status_code
        except httpx2.HTTPError as exc:
            self.failed += 1
            raise HttpError(f"GET {url} failed: {exc}") from exc
        if status >= 400:
            self.failed += 1
        return status

    def status(self, url: str) -> int:
        """Return the final status without downloading the body (link checks)."""
        self._throttle(url)
        return self._status_request(url)

    def _probe_lock(self, host: str) -> threading.Lock:
        with self._probe_locks_guard:
            lock = self._probe_locks.get(host)
            if lock is None:
                lock = threading.Lock()
                self._probe_locks[host] = lock
            return lock

    def _new_probe_client(self) -> httpx2.Client:
        transport = self._external_transport
        if transport is None and self._validate_outbound:
            transport = PinnedTransport()
        return httpx2.Client(
            headers=self._headers,
            follow_redirects=False,
            timeout=self.settings.request_timeout,
            transport=transport,
            event_hooks=guarded_event_hooks() if self._validate_outbound else None,
        )

    def probe(self, url: str) -> int | None:
        """Non-blocking per-host probe with a fresh cookie jar and shared host pacing."""
        host = urlparse(url).netloc
        lock = self._probe_lock(host)
        if not lock.acquire(blocking=False):
            return None
        try:
            if not self._throttle_client.try_acquire(url):
                return None
            client = self._new_probe_client()
            try:
                return self._status_request(url, client)
            finally:
                client.cookies.clear()
                if self._external_transport is None:
                    client.close()
        finally:
            lock.release()

    def get(self, url: str, **kwargs: object) -> httpx2.Response:
        return self._request("GET", url, **kwargs)

    def post(self, url: str, data: dict | None = None, **kwargs: object) -> httpx2.Response:
        return self._request("POST", url, data=data, **kwargs)
