"""Bounded response reading and manual redirect handling.

Both guards exist for scraped, untrusted URLs: a response must not exhaust memory even when
it is compressed, and automatic redirects must not read intermediate bodies (httpx2 does that
before ``stream()`` returns) nor skip the SSRF check on a hop.
"""

from __future__ import annotations

import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from urllib.parse import urljoin

import brotli
import httpx2

GZIP = frozenset({"gzip", "x-gzip"})
REDIRECT_STATUS = frozenset({301, 302, 303, 307, 308})
MAX_REDIRECTS = 10
BROTLI_SLICE_BYTES = 1024


class BodyLimitExceeded(RuntimeError):
    """The decoded response body grew past the configured allowance."""


class TooManyRedirects(httpx2.HTTPError):
    """The response kept redirecting past the hop budget."""


class _DeflateDecoder:
    """Decode zlib-wrapped deflate with the raw-deflate fallback some servers need."""

    def __init__(self) -> None:
        """Start with the zlib-wrapped decoder and switch only if the header is rejected."""
        self._inner = zlib.decompressobj(zlib.MAX_WBITS)
        self._started = False

    @property
    def unconsumed_tail(self) -> bytes:
        """Compressed bytes left over by the last bounded ``decompress`` call."""
        return self._inner.unconsumed_tail

    def decompress(self, data: bytes, max_length: int) -> bytes:
        """Decompress one chunk, falling back to raw deflate on the first failure."""
        if not self._started:
            self._started = True
            try:
                return self._inner.decompress(data, max_length)
            except zlib.error:
                self._inner = zlib.decompressobj(-zlib.MAX_WBITS)
        return self._inner.decompress(data, max_length)

    def flush(self) -> bytes:
        """Return any trailing decoded bytes."""
        return self._inner.flush()


def _decoder(encoding: str):
    """Return a decompressor for a single supported encoding, ``None`` or ``False``."""
    name = encoding.strip().lower()
    if name in ("", "identity"):
        return None
    if name in GZIP:
        return zlib.decompressobj(16 + zlib.MAX_WBITS)
    if name == "deflate":
        return _DeflateDecoder()
    if name == "br":
        return brotli.Decompressor()
    # Unknown or stacked encodings: let httpx2 decode them, but still count decoded bytes.
    return False


def _inflate(decoder, data: bytes, allowance: int) -> bytes:
    """Decompress ``data`` while never producing more than ``allowance`` bytes.

    ``max_length`` bounds the zlib output of each call; ``unconsumed_tail`` feeds the rest
    back in, so a small gzip payload cannot allocate a huge decoded chunk in one step.
    """
    output = bytearray()
    pending = data
    while pending:
        room = allowance - len(output) + 1
        if room <= 0:
            raise BodyLimitExceeded
        chunk = decoder.decompress(pending, room)
        output.extend(chunk)
        if len(output) > allowance:
            raise BodyLimitExceeded
        pending = decoder.unconsumed_tail
        if not pending:
            break
    return bytes(output)


def _inflate_brotli(decoder: brotli.Decompressor, raw: bytes, allowance: int) -> bytes:
    """Decompress brotli with a bounded output buffer, checking between drained chunks."""
    output = bytearray()
    pending = raw
    while True:
        limit = max(1, min(allowance - len(output) + 1, BROTLI_SLICE_BYTES))
        chunk = decoder.process(pending, limit)
        pending = b""
        output.extend(chunk)
        if len(output) > allowance:
            raise BodyLimitExceeded
        if decoder.is_finished() or chunk == b"":
            break
    return bytes(output)


def _decode_chunk(decoder, raw: bytes, allowance: int) -> bytes:
    """Decode one raw chunk; ``None`` means identity and ``False`` is handled by the caller."""
    if not raw:
        return b""
    if decoder is None:
        return raw
    if isinstance(decoder, brotli.Decompressor):
        return _inflate_brotli(decoder, raw, allowance)
    return _inflate(decoder, raw, allowance)


def _flush_decoder(decoder) -> bytes:
    """Return any trailing decoded bytes for a zlib-family decoder."""
    if decoder is None or isinstance(decoder, brotli.Decompressor):
        return b""
    return decoder.flush()


def _iter_httpx2_decoded(response: httpx2.Response, max_bytes: int) -> Iterator[bytes]:
    """Fallback for encodings we cannot decode incrementally; still count decoded bytes."""
    total = 0
    for chunk in response.iter_bytes():
        total += len(chunk)
        if total > max_bytes:
            raise BodyLimitExceeded
        yield chunk


def _iter_stream(response: httpx2.Response, decoder, max_bytes: int) -> Iterator[bytes]:
    """Decode the raw stream chunk by chunk, checking the running total."""
    total = 0
    try:
        for raw in response.iter_raw():
            chunk = _decode_chunk(decoder, raw, max_bytes - total)
            if not chunk:
                continue
            total += len(chunk)
            if total > max_bytes:
                raise BodyLimitExceeded
            yield chunk
        tail = _flush_decoder(decoder)
        if tail:
            total += len(tail)
            if total > max_bytes:
                raise BodyLimitExceeded
            yield tail
    except (zlib.error, brotli.error) as exc:
        raise BodyLimitExceeded from exc


def iter_bounded(response: httpx2.Response, max_bytes: int) -> Iterator[bytes]:
    """Yield decoded body chunks, raising as soon as ``max_bytes`` is exceeded."""
    if response.is_stream_consumed:
        # Transports built on ``Response(content=...)`` (MockTransport, tests) hand back an
        # already-decoded body; there is no stream left to bound.
        body = response.content
        if len(body) > max_bytes:
            raise BodyLimitExceeded
        if body:
            yield body
        return
    decoder = _decoder(response.headers.get("content-encoding", ""))
    if decoder is False:
        yield from _iter_httpx2_decoded(response, max_bytes)
    else:
        yield from _iter_stream(response, decoder, max_bytes)


def read_bounded(response: httpx2.Response, max_bytes: int) -> bytes:
    """Return the decoded body, raising :class:`BodyLimitExceeded` past the cap."""
    body = bytearray()
    for chunk in iter_bounded(response, max_bytes):
        body.extend(chunk)
    return bytes(body)


@contextmanager
def stream_with_redirects(
    client: httpx2.Client,
    method: str,
    url: str,
    **kwargs: object,
) -> Iterator[httpx2.Response]:
    """Open a stream and follow redirects without reading the intermediate bodies.

    Each hop is an independent ``send`` so request hooks (the SSRF guard) run per hop. The
    final response is yielded open for the caller to read and close.
    """
    current = url
    verb = method.upper()
    for _ in range(MAX_REDIRECTS + 1):
        request = client.build_request(verb, current, **kwargs)
        response = client.send(request, stream=True, follow_redirects=False)
        location = response.headers.get("location")
        if response.status_code in REDIRECT_STATUS and location:
            target = urljoin(str(response.url), location)
            response.close()
            current = target
            if response.status_code in {301, 302, 303} and verb not in {"GET", "HEAD"}:
                verb = "GET"
                for name in ("data", "content", "json", "files"):
                    kwargs.pop(name, None)
            continue
        try:
            yield response
        finally:
            response.close()
        return
    raise TooManyRedirects(f"{method} {url} exceeded {MAX_REDIRECTS} redirects")
