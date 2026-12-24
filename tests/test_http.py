"""The outbound HTTP client can enforce the SSRF guard on initial requests and redirects."""

from __future__ import annotations

import gzip
import threading
import time

import httpx2
import pytest

from imovel.http import HttpClient, HttpError
from imovel.netguard import OutboundURLRejected


class _RecordingStream(httpx2.SyncByteStream):
    """A stream that counts how many chunks a reader actually consumes."""

    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks
        self.consumed = 0
        self.closed = False

    def __iter__(self):
        for chunk in self._chunks:
            self.consumed += 1
            yield chunk

    def close(self) -> None:
        self.closed = True


def test_guarded_client_rejects_a_private_initial_url(settings):
    def handler(request):
        pytest.fail(f"unexpected request to {request.url}")

    with HttpClient(
        settings,
        transport=httpx2.MockTransport(handler),
        validate_outbound=True,
    ) as client:
        with pytest.raises(OutboundURLRejected):
            client.get("http://127.0.0.1:8000/admin")


def test_guarded_client_rejects_a_redirect_to_a_private_address(settings):
    calls: list[str] = []

    def handler(request):
        calls.append(str(request.url))
        return httpx2.Response(302, headers={"Location": "http://127.0.0.1:9101/secret"})

    with HttpClient(
        settings,
        transport=httpx2.MockTransport(handler),
        validate_outbound=True,
    ) as client:
        with pytest.raises(OutboundURLRejected):
            client.get("https://public.example/listing")

    # The redirect target was never requested.
    assert calls == ["https://public.example/listing"]


def test_status_returns_the_final_code(settings):
    calls: list[str] = []

    def handler(request):
        calls.append(str(request.url))
        return httpx2.Response(404, content=b"missing")

    with HttpClient(settings, transport=httpx2.MockTransport(handler)) as client:
        assert client.status("https://public.example/listing") == 404
    assert calls == ["https://public.example/listing"]


def test_response_size_is_capped(settings):
    def handler(request):
        return httpx2.Response(200, content=b"x" * 2048)

    capped = settings.model_copy(update={"max_response_bytes": 1024})
    with HttpClient(capped, transport=httpx2.MockTransport(handler)) as client:
        with pytest.raises(HttpError):
            client.get("https://public.example/listing")


def test_compressed_response_is_capped_before_the_next_chunk(settings):
    """A gzip bomb must be stopped while decoding, not after a huge chunk is allocated."""
    stream = _RecordingStream([gzip.compress(b"x" * 4096), b"never-read"])

    def handler(request):
        return httpx2.Response(
            200,
            headers={"Content-Encoding": "gzip"},
            stream=stream,
        )

    capped = settings.model_copy(update={"max_response_bytes": 1024})
    with HttpClient(capped, transport=httpx2.MockTransport(handler)) as client:
        with pytest.raises(HttpError):
            client.get("https://public.example/listing")

    assert stream.consumed == 1
    assert stream.closed


def test_intermediate_redirect_body_is_not_read(settings):
    """Automatic redirects used to consume a public 302 body before validating the target."""
    stream = _RecordingStream([b"x" * 4096])
    calls: list[str] = []

    def handler(request):
        calls.append(str(request.url))
        if str(request.url).endswith("/start"):
            return httpx2.Response(
                302,
                headers={"Location": "https://public.example/final"},
                stream=stream,
            )
        return httpx2.Response(200, content=b"ok")

    capped = settings.model_copy(update={"max_response_bytes": 1024})
    with HttpClient(capped, transport=httpx2.MockTransport(handler)) as client:
        response = client.get("https://public.example/start")

    assert response.text == "ok"
    assert stream.consumed == 0
    assert calls == ["https://public.example/start", "https://public.example/final"]


def test_streamed_response_keeps_text_and_url(settings):
    def handler(request):
        return httpx2.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            content=b"<h1>ok</h1>",
        )

    with HttpClient(settings, transport=httpx2.MockTransport(handler)) as client:
        response = client.get("https://public.example/listing")

    assert response.text == "<h1>ok</h1>"
    assert str(response.url) == "https://public.example/listing"


def test_retry_exhaustion_keeps_the_status_and_skips_the_last_sleep(settings, monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr("imovel.http.time.sleep", sleeps.append)
    capped = settings.model_copy(update={"max_retries": 1, "rate_limit_seconds": 0})

    def handler(_request):
        return httpx2.Response(503, content=b"busy")

    with HttpClient(capped, transport=httpx2.MockTransport(handler)) as client:
        with pytest.raises(HttpError) as error:
            client.get("https://public.example/listing")

    assert error.value.status == 503
    assert sleeps == []


def test_throttle_first_request_does_not_sleep(monkeypatch):
    """The first request to a host has no previous hit to wait for."""
    from imovel.http import Throttle

    slept: list[float] = []

    def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    def fake_monotonic() -> float:
        return 1.0

    monkeypatch.setattr("imovel.http.time.sleep", fake_sleep)
    monkeypatch.setattr("imovel.http.time.monotonic", fake_monotonic)
    throttle = Throttle(30.0)

    throttle.wait("https://example.com/a")
    assert slept == []

    throttle.wait("https://example.com/b")
    assert len(slept) == 1
    assert 27.0 <= slept[0] <= 39.0


def test_throttle_does_not_block_other_hosts_while_sleeping(monkeypatch):
    """A slow host must not hold the throttle lock while it waits."""
    from imovel.http import Throttle

    sleeping = threading.Event()
    release = threading.Event()

    def fake_sleep(_seconds: float) -> None:
        sleeping.set()
        release.wait(2)

    monkeypatch.setattr("imovel.http.time.sleep", fake_sleep)
    throttle = Throttle(30.0)
    throttle.wait("https://a.example/1")
    worker = threading.Thread(target=throttle.wait, args=("https://a.example/2",))
    worker.start()
    assert sleeping.wait(2)

    started = time.monotonic()
    throttle.wait("https://b.example/1")
    elapsed = time.monotonic() - started
    release.set()
    worker.join(2)

    assert elapsed < 0.5
    assert not worker.is_alive()


def test_brotli_bomb_is_capped(settings):
    """Brotli output is bounded while draining, not after a huge allocation."""
    import brotli

    stream = _RecordingStream([brotli.compress(b"\0" * 200_000), b"never-read"])

    def handler(request):
        return httpx2.Response(200, headers={"Content-Encoding": "br"}, stream=stream)

    capped = settings.model_copy(update={"max_response_bytes": 1024})
    with HttpClient(capped, transport=httpx2.MockTransport(handler)) as client:
        with pytest.raises(HttpError):
            client.get("https://public.example/listing")

    assert stream.consumed == 1
    assert stream.closed


def test_throttle_records_effective_time_after_delayed_sleep(monkeypatch):
    """After an overshooting sleep, the next request still waits the full interval."""
    from imovel.http import Throttle

    clock = [0.0]
    slept: list[float] = []

    def fake_monotonic() -> float:
        return clock[0]

    def fake_sleep(seconds: float) -> None:
        slept.append(seconds)
        clock[0] += seconds + 2.0

    monkeypatch.setattr("imovel.http.time.monotonic", fake_monotonic)
    monkeypatch.setattr("imovel.http.time.sleep", fake_sleep)
    monkeypatch.setattr("imovel.http.random.uniform", lambda _a, _b: 1.0)
    throttle = Throttle(10.0)

    throttle.wait("https://a.example/1")
    throttle.wait("https://a.example/2")
    throttle.wait("https://a.example/3")

    assert slept == [10.0, 10.0]


def test_probe_isolates_cookies_and_skips_a_paced_host(settings):
    """Each probe gets a clean cookie jar; pacing skips without sleeping."""
    seen: list[str | None] = []
    calls: list[str] = []

    def handler(request):
        calls.append(str(request.url))
        seen.append(request.headers.get("cookie"))
        return httpx2.Response(200, headers={"Set-Cookie": "affinity=1; Path=/"}, content=b"ok")

    capped = settings.model_copy(update={"rate_limit_seconds": 0})
    with HttpClient(capped, transport=httpx2.MockTransport(handler)) as client:
        assert client.probe("https://public.example/a") == 200
        assert client.probe("https://public.example/b") == 200
    assert seen == [None, None]
    assert len(calls) == 2

    paced = settings.model_copy(update={"rate_limit_seconds": 30})
    calls.clear()
    with HttpClient(paced, transport=httpx2.MockTransport(handler)) as client:
        assert client.probe("https://public.example/a") == 200
        assert client.probe("https://public.example/b") is None
    assert len(calls) == 1


def test_probe_isolates_host_slots_during_a_slow_request(settings):
    """A slow probe on one host must not consume another host's probe slot."""
    started = threading.Event()
    release = threading.Event()

    def handler(request):
        if "slow.example" in str(request.url):
            started.set()
            release.wait(2)
        return httpx2.Response(200, content=b"ok")

    with HttpClient(settings, transport=httpx2.MockTransport(handler)) as client:
        result: list[int | None] = []
        worker = threading.Thread(
            target=lambda: result.append(client.probe("https://slow.example/a"))
        )
        worker.start()
        assert started.wait(2)
        try:
            assert client.probe("https://fast.example/a") == 200
        finally:
            release.set()
            worker.join(2)
    assert result == [200]
