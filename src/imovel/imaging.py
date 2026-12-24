"""On-demand image proxy: host allowlist, thumbnail rewriting and a disk cache."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
import threading
import time
from collections import OrderedDict
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse, urlsplit

import httpx2

from .bodylimit import BodyLimitExceeded, read_bounded, stream_with_redirects
from .config import PROJECT_ROOT, Settings
from .netguard import OutboundURLRejected, PinnedTransport, validate_outbound_url

logger = logging.getLogger(__name__)
URL_REJECTED_ERROR = "url rejected"

DEFAULT_ALLOWED_HOSTS: tuple[str, ...] = (
    "cdn.chavesnamao.com.br",
    "chavesnamao.com.br",
    "img.kenlo.io",
    "imgs.kenlo.io",
    "cdn.imoview.com.br",
    "resizedimgs.vivareal.com",
    "resizedimgs.zapimoveis.com.br",
    "img.olx.com.br",
    "images.olx.com.br",
    "imgbr.imovelwebcdn.com",
    "naventcdn.com",
    "http2.mlstatic.com",
    "imovelweb.com.br",
)

# Per-host thumbnail rules: host -> value used for the ``action`` query parameter.
DIMENSION_PATTERN = re.compile(r"dimension=\d+x\d+")
BIN_SUFFIX = ".bin"
JSON_SUFFIX = ".json"
MISS_SUFFIX = ".miss"
CACHE_SUFFIXES = frozenset({BIN_SUFFIX, JSON_SUFFIX, MISS_SUFFIX})

ALLOWED_IMAGE_TYPES = frozenset(
    {"image/jpeg", "image/png", "image/webp", "image/gif", "image/avif"}
)
DEFAULT_MAX_BYTES = 8 * 1024 * 1024
DEFAULT_NEGATIVE_TTL_SECONDS = 86400
DEFAULT_CACHE_MAX_MB = 2048
DEFAULT_TIMEOUT = 10.0  # shorter than request_timeout: images are on the page's critical path
CACHE_TARGET_RATIO = 0.9
MAX_WIDTH = 4096


def _magic_matches(media_type: str, data: bytes) -> bool:
    """Check that the downloaded bytes match the declared raster media type."""
    if media_type == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if media_type == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if media_type == "image/gif":
        return data.startswith((b"GIF87a", b"GIF89a"))
    if media_type == "image/webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if media_type == "image/avif":
        return _is_avif(data)
    return False


AVIF_BRANDS = frozenset({b"avif", b"avis"})


def _avif_brand_at(view: memoryview, position: int) -> bool:
    """Compare four brand bytes in place without materializing another bytes object."""
    return any(view[position : position + 4] == brand for brand in AVIF_BRANDS)


def _is_avif(data: bytes) -> bool:
    """Check the ``ftyp`` box bounds (incl. 64-bit largesize) and AVIF brands."""
    if len(data) < 16 or data[4:8] != b"ftyp":
        return False
    box_size = int.from_bytes(data[:4], "big")
    header = 8
    if box_size == 1:
        box_size = int.from_bytes(data[8:16], "big")
        header = 16
        if box_size < header:
            return False
    end = len(data) if box_size == 0 else box_size
    if end > len(data) or end < header + 8:
        return False
    view = memoryview(data)
    if _avif_brand_at(view, header):
        return True
    return any(_avif_brand_at(view, pos) for pos in range(header + 8, end - 3, 4))


class ImageError(Exception):
    """Base class for image proxy failures."""


class ImageURLRejected(ImageError):
    """The URL scheme or host is not allowed (bad scheme, userinfo or non-allowlisted host)."""


class ImageUnavailable(ImageError):
    """The upstream could not provide a usable image (network, status, content type or size)."""


class _Flight:
    """Shared outcome of one in-flight cache fill."""

    __slots__ = ("error", "event", "result")

    def __init__(self) -> None:
        self.event = threading.Event()
        self.result: tuple[bytes, str] | None = None
        self.error: BaseException | None = None


class ImageProxy:
    """Fetch listing images through a host allowlist and a local disk cache."""

    # Cached entries are stored as ``<sha256>.bin`` plus a JSON sidecar with the media type,
    # effective URL and creation timestamp. Upstream failures leave a short-lived
    # ``<sha256>.miss`` marker so repeated requests do not hammer the origin.

    def __init__(
        self,
        settings: Settings,
        cache_dir: Path | None = None,
        transport: httpx2.BaseTransport | None = None,
    ) -> None:
        """Prepare the cache directory and the upstream HTTP client."""
        self.settings = settings
        self.cache_dir = Path(cache_dir) if cache_dir is not None else PROJECT_ROOT / "data" / "img-cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._user_agent = getattr(settings, "user_agent", "imovel-image-proxy/0.1")
        self._client = httpx2.Client(
            transport=transport if transport is not None else PinnedTransport(),
            follow_redirects=False,
            event_hooks={"request": [self._validate_request]},
            timeout=getattr(settings, "images_timeout", DEFAULT_TIMEOUT),
        )
        self._cache_lock = threading.Lock()
        # One in-flight download per cache key: concurrent requests wait for the leader
        # instead of duplicating upstream work.
        self._inflight_lock = threading.Lock()
        self._inflight: dict[str, _Flight] = {}
        self._cache_cap = int(
            getattr(settings, "images_cache_max_mb", DEFAULT_CACHE_MAX_MB) * 1024 * 1024
        )
        # Measured once: otherwise every write would have to stat the whole cache directory.
        self._miss_bytes = 0
        self._cache_bytes = self._measure_cache()
        # Media types are tiny but parsing the JSON sidecar on every hit is avoidable.
        self._meta_cache: OrderedDict[str, str] = OrderedDict()
        self._meta_lock = threading.Lock()
        self._meta_cache_size = 2048
        self._stats_lock = threading.Lock()
        self._stats = {"success": 0, "failure": 0, "rejected": 0, "last_error": None}
        if getattr(settings, "images_clear_misses_on_start", False):
            self._clear_misses()
        self._evict()

    def _clear_misses(self) -> int:
        """Remove negative-cache markers so a fixed egress retries immediately."""
        return self.clear_misses()

    def clear_misses(self) -> int:
        """Remove every ``*.miss`` marker and return how many were deleted."""
        removed = 0
        try:
            for path in self.cache_dir.glob("*.miss"):
                try:
                    self._remove_miss(path)
                    removed += 1
                except OSError:
                    continue
        except OSError:
            return removed
        if removed:
            logger.info("cleared %s stale image negative-cache markers", removed)
        return removed

    def _record(self, outcome: str, error: str | None = None) -> None:
        with self._stats_lock:
            self._stats[outcome] += 1
            if error is not None:
                self._stats["last_error"] = error

    def stats(self) -> dict[str, object]:
        """Return counters for the status page without exposing image URLs."""
        with self._stats_lock:
            data = dict(self._stats)
        try:
            misses = sum(1 for _ in self.cache_dir.glob("*.miss"))
        except OSError:
            misses = 0
        data["misses"] = misses
        data["cache_mb"] = round(self._cache_bytes / (1024 * 1024), 1)
        return data

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> ImageProxy:
        """Return the proxy for ``with`` blocks."""
        return self

    def __exit__(self, *_exc: object) -> None:
        """Close the upstream HTTP client."""
        self.close()

    def fetch(self, url: str, width: int | None = None) -> tuple[bytes, str]:
        """Return ``(content, media_type)`` for ``url``, using the disk cache when possible."""
        try:
            self._validate_url(url)
        except ImageURLRejected:
            self._record("rejected", URL_REJECTED_ERROR)
            raise
        effective_url = self._rewrite(url, width)
        # The rewrite already carries the width; adding it again would let w=1..4096
        # create thousands of identical entries for URLs without a dimension parameter.
        key = self._cache_key(effective_url)

        while True:
            cached = self._read_cache(key)
            if cached is not None:
                self._record("success")
                return cached
            flight, leader = self._claim_flight(key)
            if not leader:
                result = self._await_flight(flight)
                if result is not None:
                    return result
                continue
            try:
                result = self._fetch_and_store(url, effective_url, key)
                flight.result = result
                return result
            except BaseException as exc:
                flight.error = exc
                raise
            finally:
                self._release_flight(key, flight)

    def _await_flight(self, flight: _Flight) -> tuple[bytes, str] | None:
        """Wait for the leader's outcome and record a shared failure for this caller."""
        flight.event.wait()
        if flight.error is not None:
            if isinstance(flight.error, ImageURLRejected):
                self._record("rejected", URL_REJECTED_ERROR)
            elif isinstance(flight.error, ImageUnavailable):
                self._record("failure", type(flight.error).__name__)
            raise flight.error
        if flight.result is not None:
            self._record("success")
            return flight.result
        return None

    def _claim_flight(self, key: str) -> tuple[_Flight, bool]:
        """Return the in-flight record for ``key`` and whether this caller is the leader."""
        with self._inflight_lock:
            flight = self._inflight.get(key)
            if flight is not None:
                return flight, False
            flight = _Flight()
            self._inflight[key] = flight
            return flight, True

    def _release_flight(self, key: str, flight: _Flight) -> None:
        """Remove ``key`` from the in-flight map and wake threads waiting on it."""
        with self._inflight_lock:
            if self._inflight.get(key) is flight:
                del self._inflight[key]
        flight.event.set()

    def _fetch_and_store(self, url: str, effective_url: str, key: str) -> tuple[bytes, str]:
        """Download one image (leader of the single-flight group) and persist it."""
        miss_age = self._miss_age(key)
        if miss_age is not None:
            ttl = getattr(self.settings, "images_negative_ttl_seconds", DEFAULT_NEGATIVE_TTL_SECONDS)
            if miss_age < ttl:
                logger.debug("image negative cache hit for %s", key)
                self._record("failure", "negative cache")
                raise ImageUnavailable(f"recent upstream failure for {effective_url}")
            try:
                self._remove_miss(self._miss_path(key))
            except OSError:
                logger.debug("could not remove expired image miss for %s", key, exc_info=True)

        referer = f"https://{urlparse(url).netloc}/"
        try:
            content, media_type = self._download(effective_url, referer)
        except ImageURLRejected:
            # A rejected URL is a client error and must never poison the cache.
            self._record("rejected", URL_REJECTED_ERROR)
            raise
        except ImageUnavailable as exc:
            self._record("failure", type(exc).__name__)
            try:
                self._write_miss(key)
            except OSError:
                logger.debug("could not persist image miss for %s", key, exc_info=True)
            raise

        try:
            self._write_cache(key, effective_url, content, media_type)
            self._note_write(len(content))
        except OSError:
            # A read-only or full cache disk must not turn a usable upstream image into an
            # error; serve it and try the cache again on the next request.
            logger.warning("could not cache image %s", key, exc_info=True)
        self._record("success")
        logger.debug("cached image %s (%s bytes)", key, len(content))
        return content, media_type

    def _rewrite(self, url: str, width: int | None) -> str:
        """Upscale the CDN variant when the URL already carries a ``dimension`` param."""
        # Appending parameters returns 404 on these CDNs, but *replacing* an existing
        # ``dimension=614x297`` works and yields a much larger image (11 KB -> 62 KB at 1200
        # px). Hosts without the parameter are passed through untouched.
        if not width:
            return url
        width = max(1, min(int(width), MAX_WIDTH))
        if not DIMENSION_PATTERN.search(url):
            return url
        height = max(1, width * 3 // 4)
        return DIMENSION_PATTERN.sub(f"dimension={width}x{height}", url)

    def _validate_url(self, url: str) -> str:
        """Validate scheme, userinfo and host; return the normalised host."""
        try:
            parts = urlsplit(url)
        except ValueError as error:
            raise ImageURLRejected("invalid image URL") from error
        if parts.scheme.lower() != "https":
            raise ImageURLRejected(f"only https image URLs are allowed: {url!r}")
        if parts.username is not None or parts.password is not None:
            raise ImageURLRejected("image URLs must not contain userinfo")
        host = (parts.hostname or "").lower()
        if not host:
            raise ImageURLRejected("image URL has no host")
        if not self._host_allowed(host):
            raise ImageURLRejected(f"image host is not allowlisted: {host}")
        try:
            port = parts.port
        except ValueError as error:
            raise ImageURLRejected("image URL has an invalid port") from error
        if port not in (None, 443):
            raise ImageURLRejected("image URLs must use the default https port")
        return host

    def _host_allowed(self, host: str) -> bool:
        suffixes = getattr(self.settings, "allowed_image_hosts", None)
        if not suffixes:
            suffixes = getattr(self.settings, "images_allowed_hosts", DEFAULT_ALLOWED_HOSTS)
        for raw_suffix in suffixes:
            suffix = str(raw_suffix).strip().lower().lstrip(".")
            if suffix and (host == suffix or host.endswith("." + suffix)):
                return True
        return False

    def _validate_request(self, request: httpx2.Request) -> None:
        """Apply the allowlist and the private-address guard to every redirect hop."""
        url = str(request.url)
        self._validate_url(url)
        try:
            validate_outbound_url(url)
        except OutboundURLRejected as error:
            raise ImageURLRejected(str(error)) from error

    def _download(self, url: str, referer: str) -> tuple[bytes, str]:
        """Fetch an image and enforce the response size limit."""
        host = urlparse(url).netloc
        headers = {
            "User-Agent": self._user_agent,
            "Referer": referer,
            # Do not let a gzip/deflate body expand past the byte budget.
            "Accept-Encoding": "identity",
        }
        max_bytes = int(getattr(self.settings, "images_max_bytes", DEFAULT_MAX_BYTES))
        try:
            with stream_with_redirects(self._client, "GET", url, headers=headers) as response:
                if response.status_code != 200:
                    logger.warning("image request for %s returned HTTP %s", host, response.status_code)
                    raise ImageUnavailable(f"HTTP {response.status_code} for {url}")

                declared = response.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > max_bytes:
                    logger.warning("image request for %s declared %s bytes", host, declared)
                    raise ImageUnavailable(f"image is larger than {max_bytes} bytes: {url}")

                media_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                if media_type not in ALLOWED_IMAGE_TYPES:
                    logger.warning("image request for %s returned content type %r", host, media_type)
                    raise ImageUnavailable(f"unsupported image content type for {url}")

                try:
                    data = read_bounded(response, max_bytes)
                except BodyLimitExceeded:
                    logger.warning("image request for %s exceeded %s bytes", host, max_bytes)
                    raise ImageUnavailable(f"image is larger than {max_bytes} bytes: {url}") from None
                if not _magic_matches(media_type, data):
                    logger.warning("image request for %s payload does not match %s", host, media_type)
                    raise ImageUnavailable(f"image payload does not match {media_type} for {url}")
        except httpx2.HTTPError as exc:
            logger.warning("image request for %s failed: %s", host, exc)
            raise ImageUnavailable(f"failed to fetch image {url}") from exc
        return data, media_type

    def _cache_key(self, url: str) -> str:
        return hashlib.sha256(url.encode("utf-8")).hexdigest()

    def _cached_media_type(self, key: str) -> str | None:
        with self._meta_lock:
            media_type = self._meta_cache.get(key)
            if media_type is not None:
                self._meta_cache.move_to_end(key)
            return media_type

    def _remember_media_type(self, key: str, media_type: str) -> None:
        with self._meta_lock:
            self._meta_cache[key] = media_type
            self._meta_cache.move_to_end(key)
            while len(self._meta_cache) > self._meta_cache_size:
                self._meta_cache.popitem(last=False)

    def _forget_media_type(self, key: str) -> None:
        with self._meta_lock:
            self._meta_cache.pop(key, None)

    def _invalidate(self, key: str) -> None:
        """Remove a cache entry (an SVG stored before the download-side rejection landed)."""
        removed = 0
        for suffix in (BIN_SUFFIX, JSON_SUFFIX):
            path = self.cache_dir / f"{key}{suffix}"
            try:
                removed += path.stat().st_size
            except OSError:
                pass
            self._unlink(path)
        self._forget_media_type(key)
        if removed:
            with self._cache_lock:
                self._cache_bytes = max(0, self._cache_bytes - removed)

    def _read_cache(self, key: str) -> tuple[bytes, str] | None:
        try:
            content = (self.cache_dir / f"{key}.bin").read_bytes()
        except OSError:
            return None

        media_type = self._cached_media_type(key)
        if media_type is None:
            try:
                meta = json.loads((self.cache_dir / f"{key}.json").read_text(encoding="utf-8"))
                media_type = str(meta["content_type"])
            except (OSError, ValueError, KeyError, TypeError):
                return None
            self._remember_media_type(key, media_type)
        if media_type.lower().startswith("image/svg"):
            # A pre-upgrade cache may still hold an SVG; drop it instead of serving it.
            logger.warning("dropping cached SVG image %s", key)
            self._invalidate(key)
            return None
        logger.debug("image cache hit for %s", key)
        return content, media_type

    def _write_cache(self, key: str, url: str, content: bytes, media_type: str) -> None:
        meta = {
            "content_type": media_type,
            "url": url,
            "created_at": datetime.now(UTC).isoformat(),
        }
        self._atomic_write(self.cache_dir / f"{key}.bin", content)
        self._atomic_write(self.cache_dir / f"{key}.json", json.dumps(meta).encode("utf-8"))
        self._remember_media_type(key, media_type)

    def _miss_path(self, key: str) -> Path:
        return self.cache_dir / f"{key}.miss"

    def _miss_age(self, key: str) -> float | None:
        path = self._miss_path(key)
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            created_at = datetime.fromisoformat(str(payload["created_at"]))
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError):
            self._remove_miss(path)
            return None
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=UTC)
        return (datetime.now(UTC) - created_at).total_seconds()

    def _remove_miss(self, path: Path) -> None:
        with self._cache_lock:
            try:
                size = path.stat().st_size
                path.unlink()
            except FileNotFoundError:
                return
            self._miss_bytes = max(0, self._miss_bytes - size)
            self._cache_bytes = max(0, self._cache_bytes - size)

    def _write_miss(self, key: str) -> None:
        payload = {"created_at": datetime.now(UTC).isoformat()}
        data = json.dumps(payload).encode("utf-8")
        path = self._miss_path(key)
        with self._cache_lock:
            previous = path.stat().st_size if path.exists() else 0
            self._atomic_write(path, data)
            self._miss_bytes += len(data) - previous
            self._cache_bytes += len(data) - previous
        self._evict()

    def _note_write(self, size: int) -> None:
        """Account a new entry and only scan the cache when the cap may be exceeded."""
        with self._cache_lock:
            self._cache_bytes += size + 1024  # JSON sidecar overhead
            over_cap = self._cache_bytes > self._cache_cap
        if over_cap:
            self._evict()

    def _measure_cache(self) -> int:
        """Total size of the cache directory (one scan, at startup)."""
        total = 0
        try:
            for entry in self.cache_dir.iterdir():
                if not entry.is_file() or entry.suffix not in CACHE_SUFFIXES:
                    continue
                try:
                    size = entry.stat().st_size
                    total += size
                    if entry.suffix == MISS_SUFFIX:
                        self._miss_bytes += size
                except OSError:
                    continue
        except OSError:
            return 0
        return total

    def _scan_cache(self) -> tuple[dict[str, list[Path]], list[tuple[float, Path, int]], int, int] | None:
        pairs: dict[str, list[Path]] = {}
        misses: list[tuple[float, Path, int]] = []
        miss_bytes = 0
        total = 0
        try:
            for entry in self.cache_dir.iterdir():
                if not entry.is_file() or entry.suffix not in CACHE_SUFFIXES:
                    continue
                try:
                    stat = entry.stat()
                except OSError:
                    continue
                total += stat.st_size
                if entry.suffix == MISS_SUFFIX:
                    misses.append((stat.st_mtime, entry, stat.st_size))
                    miss_bytes += stat.st_size
                else:
                    pairs.setdefault(entry.stem, []).append(entry)
        except OSError:
            return None
        return pairs, misses, miss_bytes, total

    def _evict_misses(self, misses, miss_bytes: int, total: int, miss_cap: int) -> tuple[int, int]:
        if miss_bytes <= miss_cap:
            return miss_bytes, total
        for _mtime, path, size in sorted(misses):
            if miss_bytes <= miss_cap * CACHE_TARGET_RATIO:
                break
            self._unlink(path)
            total -= size
            miss_bytes -= size
        return miss_bytes, total

    def _evict_pairs(self, pairs: dict[str, list[Path]], total: int) -> tuple[int, int]:
        cutoff = time.time() - 60
        entries = []
        for paths in pairs.values():
            try:
                newest = max(path.stat().st_mtime for path in paths)
            except (OSError, ValueError):
                continue
            if newest < cutoff:
                entries.append((newest, paths))
        target = int(self._cache_cap * CACHE_TARGET_RATIO)
        removed = 0
        for _mtime, paths in sorted(entries, key=lambda item: item[0]):
            if total <= target:
                break
            for path in paths:
                try:
                    total -= path.stat().st_size
                except OSError:
                    pass
                self._unlink(path)
            self._forget_media_type(paths[0].stem)
            removed += 1
        return max(0, total), removed

    def _evict(self) -> None:
        """Drop oldest cache pairs until the directory shrinks under 90% of its cap."""
        with self._cache_lock:
            miss_cap = min(self._cache_cap // 10, 1024 * 1024)
            if self._cache_bytes <= self._cache_cap and self._miss_bytes <= miss_cap:
                return
            scanned = self._scan_cache()
            if scanned is None:
                return
            pairs, misses, miss_bytes, total = scanned
            miss_bytes, total = self._evict_misses(misses, miss_bytes, total, miss_cap)
            self._miss_bytes = miss_bytes
            if total <= self._cache_cap:
                self._cache_bytes = total
                return
            total, removed = self._evict_pairs(pairs, total)
            self._cache_bytes = total
            logger.debug("image cache evicted %s entries (%s bytes left)", removed, total)

    @staticmethod
    def _atomic_write(path: Path, data: bytes) -> None:
        fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
        temp_path = Path(temp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.replace(temp_path, path)
        except BaseException:
            temp_path.unlink(missing_ok=True)
            raise

    @staticmethod
    def _unlink(path: Path) -> None:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
