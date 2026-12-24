"""Offline tests for the image proxy: allowlist, rewriting, caching and eviction."""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import httpx2
import pytest

from imovel.imaging import ImageProxy, ImageUnavailable, ImageURLRejected

PAYLOAD = b"\x89PNG\r\n\x1a\nfake-image-bytes"
WEBP_PAYLOAD = b"RIFF\x00\x00\x00\x00WEBPfake-image-bytes"
IMAGE_HEADERS = {"Content-Type": "image/png; charset=binary"}
Handler = Callable[[httpx2.Request], httpx2.Response]


def make_settings(**overrides: object) -> SimpleNamespace:
    """Build a lightweight stand-in for ``Settings`` with only the fields used by the proxy."""
    values: dict[str, object] = {
        "user_agent": "test-agent",
        "request_timeout": 5,
        "images_timeout": 5,
        "images_allowed_hosts": ("cdn.example.com",),
        "images_cache_max_mb": 1,
        "images_max_bytes": 1024,
        "images_negative_ttl_seconds": 60,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def make_image_transport(
    calls: list[httpx2.Request] | None = None,
    content: bytes = PAYLOAD,
    content_type: str = "image/png",
) -> httpx2.MockTransport:
    """Return a transport that serves a single image and records requests."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        if calls is not None:
            calls.append(request)
        return httpx2.Response(200, headers={"Content-Type": content_type}, content=content)

    return httpx2.MockTransport(handler)


def make_rejecting_transport() -> httpx2.MockTransport:
    """Return a transport that fails the test if it is ever used."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        pytest.fail(f"unexpected HTTP request to {request.url}")

    return httpx2.MockTransport(handler)


def test_rejects_non_https_url(tmp_path: Path) -> None:
    proxy_settings = make_settings()
    transport = make_rejecting_transport()
    with ImageProxy(proxy_settings, cache_dir=tmp_path / "cache", transport=transport) as proxy:
        with pytest.raises(ImageURLRejected):
            proxy.fetch("http://cdn.example.com/photo.jpg")
        assert proxy.stats()["rejected"] == 1
        assert proxy.stats()["misses"] == 0


def test_rejects_url_with_userinfo(tmp_path: Path) -> None:
    proxy_settings = make_settings()
    transport = make_rejecting_transport()
    with ImageProxy(proxy_settings, cache_dir=tmp_path / "cache", transport=transport) as proxy:
        with pytest.raises(ImageURLRejected):
            proxy.fetch("https://user:secret@cdn.example.com/photo.jpg")


def test_rejects_host_not_allowlisted(tmp_path: Path) -> None:
    proxy_settings = make_settings()
    transport = make_rejecting_transport()
    with ImageProxy(proxy_settings, cache_dir=tmp_path / "cache", transport=transport) as proxy:
        with pytest.raises(ImageURLRejected):
            proxy.fetch("https://evil.example.net/photo.jpg")
        assert proxy.stats()["rejected"] == 1
        assert proxy.stats()["misses"] == 0


def test_rejects_redirect_to_non_allowlisted_host(tmp_path: Path) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "cdn.example.com":
            return httpx2.Response(302, headers={"Location": "https://evil.example.net/photo.jpg"})
        pytest.fail("blocked redirect must not reach the transport")

    proxy_settings = make_settings()
    transport = httpx2.MockTransport(handler)
    with ImageProxy(proxy_settings, cache_dir=tmp_path / "cache", transport=transport) as proxy:
        with pytest.raises(ImageURLRejected):
            proxy.fetch("https://cdn.example.com/photo.jpg")


def test_follows_redirect_between_allowlisted_https_hosts(tmp_path: Path) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "cdn.example.com":
            return httpx2.Response(302, headers={"Location": "https://img10.naventcdn.com/photo.jpg"})
        assert request.url.host == "img10.naventcdn.com"
        return httpx2.Response(200, headers=IMAGE_HEADERS, content=PAYLOAD)

    proxy_settings = make_settings(images_allowed_hosts=("cdn.example.com", "naventcdn.com"))
    with ImageProxy(proxy_settings, cache_dir=tmp_path, transport=httpx2.MockTransport(handler)) as proxy:
        assert proxy.fetch("https://cdn.example.com/photo.jpg") == (PAYLOAD, "image/png")


def test_extra_image_hosts_are_merged():
    """Extra hosts from the environment are added to the built-in allowlist."""
    from imovel.config import Settings

    settings = Settings(
        _env_file=None, images_extra_hosts="agency.example.com, cdn.agency.example.com"
    )
    assert "agency.example.com" in settings.allowed_image_hosts
    assert "cdn.agency.example.com" in settings.allowed_image_hosts
    assert "cdn.chavesnamao.com.br" in settings.allowed_image_hosts


def test_uses_allowed_image_hosts_override(tmp_path: Path) -> None:
    """The proxy honours the combined allowlist exposed by Settings."""
    proxy_settings = make_settings(
        allowed_image_hosts=("cdn.example.com", "extra.example.com")
    )
    with ImageProxy(
        proxy_settings, cache_dir=tmp_path / "cache", transport=make_image_transport()
    ) as proxy:
        content, media_type = proxy.fetch("https://extra.example.com/photo.jpg")

    assert content == PAYLOAD
    assert media_type == "image/png"


def test_uses_default_allowlist_when_setting_missing(tmp_path: Path) -> None:
    proxy_settings = SimpleNamespace(user_agent="test-agent", request_timeout=5)
    transport = make_image_transport()
    with ImageProxy(proxy_settings, cache_dir=tmp_path / "cache", transport=transport) as proxy:
        content, media_type = proxy.fetch("https://static.imovelweb.com.br/photo.jpg")
        navent, _ = proxy.fetch("https://img10.naventcdn.com/photo.jpg")
    assert content == PAYLOAD
    assert navent == PAYLOAD
    assert media_type == "image/png"


def test_image_timeout_is_shorter_than_the_scrape_timeout(tmp_path: Path) -> None:
    """Images are on the page's path, so the proxy must not inherit the 40 s scrape budget."""
    proxy_settings = make_settings(images_timeout=7.5)
    with ImageProxy(
        proxy_settings, cache_dir=tmp_path / "cache", transport=make_rejecting_transport()
    ) as proxy:
        assert proxy._client.timeout.read == 7.5


def test_caches_downloaded_image(tmp_path: Path) -> None:
    calls: list[httpx2.Request] = []
    proxy_settings = make_settings()
    cache_dir = tmp_path / "cache"
    with ImageProxy(
        proxy_settings, cache_dir=cache_dir, transport=make_image_transport(calls, content_type="image/png")
    ) as proxy:
        first = proxy.fetch("https://cdn.example.com/photo.png")
        second = proxy.fetch("https://cdn.example.com/photo.png")

    assert first == (PAYLOAD, "image/png")
    assert second == first
    assert len(calls) == 1
    assert len(list(cache_dir.glob("*.bin"))) == 1
    assert len(list(cache_dir.glob("*.json"))) == 1


def test_cached_svg_is_rejected_and_invalidated(tmp_path: Path) -> None:
    """A pre-upgrade cache entry must not bypass the SVG rejection on a cache hit."""
    cache_dir = tmp_path / "cache"
    transport = make_image_transport(content=b"<svg/>", content_type="image/svg+xml")
    with ImageProxy(make_settings(), cache_dir=cache_dir, transport=transport) as proxy:
        key = proxy._cache_key("https://cdn.example.com/photo.svg")
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / f"{key}.bin").write_bytes(b"<svg/>")
        (cache_dir / f"{key}.json").write_text(
            json.dumps({"content_type": "image/svg+xml"}), encoding="utf-8"
        )

        with pytest.raises(ImageUnavailable):
            proxy.fetch("https://cdn.example.com/photo.svg")

        assert not (cache_dir / f"{key}.bin").exists()


def test_existing_dimension_is_upscaled(tmp_path: Path) -> None:
    """A CDN rejects appended params but accepts a replaced dimension (bigger image)."""
    calls: list[httpx2.Request] = []
    proxy = ImageProxy(
        make_settings(images_allowed_hosts=("resizedimgs.zapimoveis.com.br",)),
        cache_dir=tmp_path,
        transport=make_image_transport(calls, content=WEBP_PAYLOAD, content_type="image/webp"),
    )

    proxy.fetch(
        "https://resizedimgs.zapimoveis.com.br/img/x.webp?action=fit-in&dimension=614x297",
        width=1200,
    )

    requested = str(calls[0].url)
    assert "dimension=1200x900" in requested
    assert "dimension=614x297" not in requested


def test_url_is_not_rewritten(tmp_path: Path) -> None:
    """Most CDNs already serve sized images; appended params return 404, so URLs pass through."""
    calls: list[httpx2.Request] = []
    proxy = ImageProxy(
        make_settings(images_allowed_hosts=("img.olx.com.br",)),
        cache_dir=tmp_path,
        transport=make_image_transport(calls, content=WEBP_PAYLOAD, content_type="image/webp"),
    )

    proxy.fetch("https://img.olx.com.br/thumbs700x500/37/1.webp", width=400)

    requested = str(calls[0].url)
    assert "dimension" not in requested
    assert "action" not in requested
    assert requested.endswith("/thumbs700x500/37/1.webp")


def test_rejects_non_image_content_type(tmp_path: Path) -> None:
    proxy_settings = make_settings()
    transport = make_image_transport(content=b"<html></html>", content_type="text/html; charset=utf-8")
    with ImageProxy(proxy_settings, cache_dir=tmp_path / "cache", transport=transport) as proxy:
        with pytest.raises(ImageUnavailable):
            proxy.fetch("https://cdn.example.com/photo.jpg")


def test_rejects_payload_over_size_limit(tmp_path: Path) -> None:
    proxy_settings = make_settings(images_max_bytes=1024)
    cache_dir = tmp_path / "cache"
    transport = make_image_transport(content=b"x" * 2048)
    with ImageProxy(proxy_settings, cache_dir=cache_dir, transport=transport) as proxy:
        with pytest.raises(ImageUnavailable):
            proxy.fetch("https://cdn.example.com/large.png")
    assert len(list(cache_dir.glob("*.miss"))) == 1


def test_cache_write_failure_still_returns_the_image(tmp_path: Path, monkeypatch):
    """A read-only or full cache disk must not hide a usable upstream image."""
    proxy = ImageProxy(
        make_settings(), cache_dir=tmp_path / "cache", transport=make_image_transport()
    )

    def failing_write(*_args, **_kwargs) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(proxy, "_atomic_write", failing_write)
    assert proxy.fetch("https://cdn.example.com/photo.png") == (PAYLOAD, "image/png")


def test_negative_cache_skips_second_request(tmp_path: Path) -> None:
    calls: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request)
        return httpx2.Response(404)

    proxy_settings = make_settings()
    cache_dir = tmp_path / "cache"
    with ImageProxy(proxy_settings, cache_dir=cache_dir, transport=httpx2.MockTransport(handler)) as proxy:
        with pytest.raises(ImageUnavailable):
            proxy.fetch("https://cdn.example.com/missing.jpg")
        with pytest.raises(ImageUnavailable):
            proxy.fetch("https://cdn.example.com/missing.jpg")

    assert len(calls) == 1
    assert len(list(cache_dir.glob("*.miss"))) == 1


def test_negative_cache_expires_and_retries(tmp_path: Path) -> None:
    calls: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx2.Response(403)
        return httpx2.Response(200, headers=IMAGE_HEADERS, content=PAYLOAD)

    proxy_settings = make_settings()
    cache_dir = tmp_path / "cache"
    with ImageProxy(proxy_settings, cache_dir=cache_dir, transport=httpx2.MockTransport(handler)) as proxy:
        with pytest.raises(ImageUnavailable):
            proxy.fetch("https://cdn.example.com/photo.jpg")

        miss_path = next(cache_dir.glob("*.miss"))
        marker = json.loads(miss_path.read_text(encoding="utf-8"))
        marker["created_at"] = "2000-01-01T00:00:00+00:00"
        miss_path.write_text(json.dumps(marker), encoding="utf-8")

        content, media_type = proxy.fetch("https://cdn.example.com/photo.jpg")

    assert content == PAYLOAD
    assert media_type == "image/png"
    assert len(calls) == 2
    assert not miss_path.exists()


def test_under_cap_does_not_rescan_the_cache(tmp_path: Path, monkeypatch) -> None:
    """A write must not stat the whole cache directory while it is well under the cap."""
    proxy_settings = make_settings(images_cache_max_mb=64)
    with ImageProxy(
        proxy_settings, cache_dir=tmp_path / "cache", transport=make_image_transport()
    ) as proxy:
        calls: list[int] = []
        monkeypatch.setattr(proxy, "_evict", lambda: calls.append(1))
        proxy.fetch("https://cdn.example.com/a.png")
        proxy.fetch("https://cdn.example.com/b.png")

    assert calls == []


def test_metadata_is_cached_in_memory(tmp_path: Path) -> None:
    """A cached image must not re-read the JSON sidecar (or re-download) on the next hit."""
    calls: list[httpx2.Request] = []
    cache_dir = tmp_path / "cache"
    url = "https://cdn.example.com/photo.png"
    with ImageProxy(
        make_settings(), cache_dir=cache_dir, transport=make_image_transport(calls)
    ) as proxy:
        proxy.fetch(url)
        (cache_dir / f"{proxy._cache_key(url)}.json").unlink()
        content, media_type = proxy.fetch(url)

    assert content == PAYLOAD
    assert media_type == "image/png"
    assert len(calls) == 1


def test_lru_eviction_removes_oldest_entry(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    oldest = cache_dir / "oldest.bin"
    oldest.write_bytes(b"x" * 600_000)
    newer = cache_dir / "newer.bin"
    newer.write_bytes(b"y" * 600_000)
    os.utime(oldest, (1_000_000, 1_000_000))
    os.utime(newer, (2_000_000, 2_000_000))

    proxy_settings = make_settings()
    with ImageProxy(
        proxy_settings, cache_dir=cache_dir, transport=make_image_transport()
    ) as proxy:
        content, media_type = proxy.fetch("https://cdn.example.com/photo.png")

    assert content == PAYLOAD
    assert media_type == "image/png"
    assert not oldest.exists()
    assert newer.exists()
    # The freshly stored entry survives alongside the newer pre-existing file.
    assert len(list(cache_dir.glob("*.bin"))) == 2


def test_rejects_svg_images(tmp_path: Path) -> None:
    """SVG can carry script, so it must never be served from the app origin."""
    proxy_settings = make_settings()
    transport = make_image_transport(
        content=b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
        content_type="image/svg+xml",
    )
    with ImageProxy(proxy_settings, cache_dir=tmp_path / "cache", transport=transport) as proxy:
        with pytest.raises(ImageUnavailable):
            proxy.fetch("https://cdn.example.com/photo.svg")


def test_rejects_an_allowlisted_host_that_resolves_private(tmp_path: Path, monkeypatch) -> None:
    """DNS must not turn an allowlisted CDN name into a path to the internal network."""
    monkeypatch.setattr("imovel.netguard.resolve_host", lambda host, port: ["10.0.0.5"])
    proxy_settings = make_settings()
    transport = make_rejecting_transport()
    with ImageProxy(proxy_settings, cache_dir=tmp_path / "cache", transport=transport) as proxy:
        with pytest.raises(ImageURLRejected):
            proxy.fetch("https://cdn.example.com/photo.jpg")


def test_rejects_a_non_default_https_port(tmp_path: Path) -> None:
    proxy_settings = make_settings()
    transport = make_rejecting_transport()
    with ImageProxy(proxy_settings, cache_dir=tmp_path / "cache", transport=transport) as proxy:
        with pytest.raises(ImageURLRejected):
            proxy.fetch("https://cdn.example.com:8443/photo.jpg")


def test_width_does_not_fragment_the_cache_without_a_dimension_param(tmp_path: Path) -> None:
    calls: list[httpx2.Request] = []
    url = "https://cdn.example.com/photo.png"
    with ImageProxy(
        make_settings(), cache_dir=tmp_path / "cache", transport=make_image_transport(calls)
    ) as proxy:
        proxy.fetch(url, width=100)
        proxy.fetch(url, width=300)

    assert len(calls) == 1
    assert len(list((tmp_path / "cache").glob("*.bin"))) == 1


def test_eviction_skips_tmp_and_miss_and_removes_pairs(tmp_path: Path) -> None:
    import time

    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    stale_bin = cache_dir / "stale.bin"
    stale_json = cache_dir / "stale.json"
    stale_bin.write_bytes(b"x" * 700_000)
    stale_json.write_text("{}", encoding="utf-8")
    old = time.time() - 3600
    os.utime(stale_bin, (old, old))
    os.utime(stale_json, (old, old))
    temp = cache_dir / ".inflight.tmp"
    temp.write_bytes(b"z")
    miss = cache_dir / "gone.miss"
    miss.write_text("{}", encoding="utf-8")

    proxy = ImageProxy(make_settings(), cache_dir=cache_dir, transport=make_image_transport())
    proxy._cache_cap = 200_000
    proxy._cache_bytes = proxy._cache_cap + 1
    proxy._evict()

    assert not stale_bin.exists()
    assert not stale_json.exists()
    assert temp.exists()
    assert miss.exists()
    assert proxy._cache_bytes == miss.stat().st_size


def test_miss_marker_counts_towards_the_cache_size(tmp_path: Path) -> None:
    proxy = ImageProxy(
        make_settings(), cache_dir=tmp_path / "cache", transport=make_image_transport()
    )
    before = proxy._cache_bytes

    proxy._write_miss(proxy._cache_key("https://cdn.example.com/missing.png"))

    assert proxy._cache_bytes > before
    proxy._cache_cap = 2000
    for index in range(10):
        proxy._write_miss(str(index))
    size = sum(path.stat().st_size for path in proxy.cache_dir.glob("*.miss"))
    assert 0 < size == proxy._cache_bytes <= 200


def test_content_length_above_the_cap_is_rejected_before_reading(tmp_path: Path) -> None:
    def handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            headers={"Content-Type": "image/png", "Content-Length": "999999"},
            content=b"x",
        )

    with ImageProxy(
        make_settings(images_max_bytes=1024),
        cache_dir=tmp_path / "cache",
        transport=httpx2.MockTransport(handler),
    ) as proxy:
        with pytest.raises(ImageUnavailable):
            proxy.fetch("https://cdn.example.com/big.png")


def test_rejects_disallowed_content_type_and_mismatched_magic_bytes(tmp_path: Path) -> None:
    """Only raster MIME types are proxied and the bytes must match the declared type."""
    png_transport = make_image_transport(content=b"GIF89a-not-a-png", content_type="image/png")
    png_proxy = ImageProxy(
        make_settings(),
        cache_dir=tmp_path / "magic-cache",
        transport=png_transport,
    )
    with pytest.raises(ImageUnavailable):
        png_proxy.fetch("https://cdn.example.com/a.png")

    svg_transport = make_image_transport(content=b"<svg/>", content_type="image/svg+xml")
    svg_proxy = ImageProxy(
        make_settings(),
        cache_dir=tmp_path / "svg-cache",
        transport=svg_transport,
    )
    with pytest.raises(ImageUnavailable):
        svg_proxy.fetch("https://cdn.example.com/a.svg")

    assert not list((tmp_path / "magic-cache").glob("*.bin"))
    assert not list((tmp_path / "svg-cache").glob("*.bin"))


def _gated_image_transport(
    calls: list[httpx2.Request], started: threading.Event, release: threading.Event
) -> httpx2.MockTransport:
    """Transport that blocks the first download until ``release`` is set."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request)
        started.set()
        release.wait()
        return httpx2.Response(200, headers={"Content-Type": "image/png"}, content=PAYLOAD)

    return httpx2.MockTransport(handler)


def _run_two_concurrent_fetches(
    proxy: ImageProxy, started: threading.Event, release: threading.Event
) -> tuple[list[tuple[bytes, str]], list[BaseException]]:
    """Run two simultaneous fetches; release the leader only after the second joins."""
    joined = threading.Event()
    original_claim = proxy._claim_flight

    def tracked_claim(key: str):
        flight, leader = original_claim(key)
        if not leader:
            joined.set()
        return flight, leader

    proxy._claim_flight = tracked_claim  # type: ignore[method-assign]
    results: list[tuple[bytes, str]] = []
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            results.append(proxy.fetch("https://cdn.example.com/same.png"))
        except BaseException as exc:  # noqa: BLE001 - collected for the assertion
            errors.append(exc)

    first = threading.Thread(target=worker)
    first.start()
    second: threading.Thread | None = None
    try:
        assert started.wait(2)
        second = threading.Thread(target=worker)
        second.start()
        assert joined.wait(2)
    finally:
        release.set()
        first.join(5)
        if second is not None:
            second.join(5)
    return results, errors


def test_concurrent_fetches_singleflight_one_download(tmp_path: Path) -> None:
    """Two simultaneous requests for the same key share a single upstream download."""
    calls: list[httpx2.Request] = []
    started = threading.Event()
    release = threading.Event()
    proxy = ImageProxy(
        make_settings(),
        cache_dir=tmp_path,
        transport=_gated_image_transport(calls, started, release),
    )

    results, errors = _run_two_concurrent_fetches(proxy, started, release)

    assert errors == []
    assert len(results) == 2
    assert len(calls) == 1


def test_avif_accepts_compatible_brand_and_rejects_unknown_ftyp():
    """MA1B major brand with avif in compatible brands passes; heic-only fails."""
    from imovel.imaging import _magic_matches

    avif = b"\x00\x00\x00\x20ftypMA1B\x00\x00\x00\x00mif1miafMA1Bavif"
    heic = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic"
    large = (
        b"\x00\x00\x00\x01ftyp"
        + (32).to_bytes(8, "big")
        + b"MA1B\x00\x00\x00\x00mif1avif"
    )
    bad_large = b"\x00\x00\x00\x01ftyp" + (12).to_bytes(8, "big") + b"MA1Bavif"
    assert _magic_matches("image/avif", avif) is True
    assert _magic_matches("image/avif", large) is True
    assert _magic_matches("image/avif", heic) is False
    assert _magic_matches("image/avif", bad_large) is False


def test_singleflight_waiters_get_result_when_cache_write_fails(tmp_path: Path, monkeypatch):
    """Waiters receive the leader's result even if persisting it to disk failed."""
    calls: list[httpx2.Request] = []
    started = threading.Event()
    release = threading.Event()
    proxy = ImageProxy(
        make_settings(),
        cache_dir=tmp_path,
        transport=_gated_image_transport(calls, started, release),
    )

    def failing_write(*_args, **_kwargs) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(proxy, "_atomic_write", failing_write)

    results, errors = _run_two_concurrent_fetches(proxy, started, release)

    assert errors == []
    assert results == [(PAYLOAD, "image/png"), (PAYLOAD, "image/png")]
    assert len(calls) == 1


def test_singleflight_waiters_count_shared_failure(tmp_path: Path) -> None:
    """Waiters record the shared ImageUnavailable failure and do not redownload."""
    calls: list[httpx2.Request] = []
    started = threading.Event()
    release = threading.Event()

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request)
        started.set()
        release.wait()
        return httpx2.Response(404)

    proxy = ImageProxy(
        make_settings(),
        cache_dir=tmp_path,
        transport=httpx2.MockTransport(handler),
    )

    results, errors = _run_two_concurrent_fetches(proxy, started, release)

    assert results == []
    assert len(errors) == 2
    assert all(isinstance(error, ImageUnavailable) for error in errors)
    assert len(calls) == 1
    assert proxy.stats()["failure"] == 2
