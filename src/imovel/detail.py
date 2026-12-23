"""On-demand extraction of a listing's details from a saved/loaded page."""
# Only generic signals are used (Open Graph tags, JSON-LD, ``<img>`` tags and prose patterns),
# so the same code works for every source without per-site branches. Missing or malformed
# markup degrades to an empty :class:`ListingDetail`.

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from decimal import Decimal
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx2

from .bodylimit import BodyLimitExceeded, read_bounded, stream_with_redirects
from .config import Settings
from .netguard import PinnedTransport, guarded_event_hooks, validate_outbound_url
from .normalize import clean_text, parse_areas_from_text, parse_decimal, strip_html
from .sources.json_ld import extract_ld_blocks

logger = logging.getLogger(__name__)

MAX_PHOTOS = 30
MAX_DESCRIPTION = 4000
# A listing page is HTML; anything much larger is either a mistake or a resource-exhaustion
# attempt. The cap is enforced while streaming when the caller supplies an ``httpx2.Client``.
DETAIL_MAX_BYTES = 5 * 1024 * 1024

CONDO_RE = re.compile(
    r"(?i)condom[ií]nio\s*(?:[:-]\s*)?(?:R\$\s*)?([\d.]+(?:,\d{2})?)(?!\w)"
)
IPTU_RE = re.compile(
    r"(?i)iptu\s*(?:[:-]\s*)?(?:R\$\s*)?([\d.]+(?:,\d{2})?)(?!\w)"
)

NON_LISTING_HINTS = (
    "logo",
    "icon",
    "sprite",
    "avatar",
    "placeholder",
    "favicon",
    "banner",
)

_SKIPPED_TAGS = frozenset({"script", "style", "noscript"})


class DetailError(Exception):
    """Base error for listing detail extraction."""


class DetailFetchError(DetailError):
    """Raised when the listing page could not be fetched; ``status`` carries the HTTP code."""

    # Callers can tell a removed listing (404/410) from a transient failure and deactivate it
    # instead of retrying forever.

    def __init__(self, message: str, status: int | None = None) -> None:
        """Store the message and, when available, the HTTP status."""
        super().__init__(message)
        self.status = status


@dataclass
class ListingDetail:
    description: str | None = None
    photos: list[str] = field(default_factory=list)
    condo_fee: Decimal | None = None
    iptu: Decimal | None = None
    area_land: Decimal | None = None
    title: str | None = None


class _PageParser(HTMLParser):
    """Collect the handful of tags the extractor cares about, tolerating bad HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.metas: list[tuple[str, str]] = []
        self.images: list[str] = []
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []
        self._skip_depth = 0
        self._in_title = False
        self._svg_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        name = tag.lower()
        if name in _SKIPPED_TAGS:
            self._skip_depth += 1
            return
        if name == "svg":
            self._svg_depth += 1
            return
        if name == "title":
            # ``<svg><title>WhatsApp</title></svg>`` is icon metadata, not the page title.
            self._in_title = self._svg_depth == 0
            return

        values = {key.lower(): value for key, value in attrs if value is not None}
        if name == "meta":
            self._add_meta(values)
        elif name == "img":
            self._add_image(values)

    def _add_meta(self, values: dict[str, str]) -> None:
        key = values.get("property") or values.get("name")
        content = values.get("content")
        if key and content:
            self.metas.append((key.strip().lower(), content))

    def _add_image(self, values: dict[str, str]) -> None:
        for attribute in ("src", "data-src"):
            candidate = values.get(attribute)
            if candidate:
                self.images.append(candidate)

    def handle_endtag(self, tag: str) -> None:
        name = tag.lower()
        if name in _SKIPPED_TAGS:
            if self._skip_depth:
                self._skip_depth -= 1
        elif name == "svg":
            if self._svg_depth:
                self._svg_depth -= 1
        elif name == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if self._in_title:
            self.title_parts.append(data)
        else:
            self.text_parts.append(data)

    @property
    def title(self) -> str:
        return clean_text(" ".join(self.title_parts))

    @property
    def text(self) -> str:
        return clean_text(" ".join(self.text_parts))


def _parse(html: str) -> _PageParser:
    parser = _PageParser()
    try:
        parser.feed(html or "")
        parser.close()
    except Exception:  # noqa: BLE001 - malformed markup must never break extraction
        logger.debug("ignoring malformed markup", exc_info=True)
    return parser


def _meta_values(parser: _PageParser, *keys: str) -> list[str]:
    wanted = {key.lower() for key in keys}
    return [value for key, value in parser.metas if key in wanted]


def _json_ld_nodes(html: str) -> list[dict[str, Any]]:
    try:
        blocks = extract_ld_blocks(html)
    except Exception:  # noqa: BLE001 - broken JSON-LD is simply ignored
        return []

    nodes: list[dict[str, Any]] = []
    for block in blocks:
        items = block if isinstance(block, list) else [block]
        for item in items:
            if not isinstance(item, dict):
                continue
            nodes.append(item)
            graph = item.get("@graph")
            if isinstance(graph, list):
                nodes.extend(node for node in graph if isinstance(node, dict))
    return nodes


def _string_list(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        url = value.get("url") or value.get("contentUrl")
        return [url] if isinstance(url, str) else []
    if isinstance(value, list):
        urls: list[str] = []
        for entry in value:
            urls.extend(_string_list(entry))
        return urls
    return []


def _absolute(candidate: str, base_url: str) -> str | None:
    candidate = candidate.strip()
    if not candidate or candidate.lower().startswith("data:"):
        return None
    try:
        resolved = urljoin(base_url, candidate)
        parsed = urlparse(resolved)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    return resolved


def _is_non_listing_asset(resolved: str) -> bool:
    path = urlparse(resolved).path.lower()
    return any(hint in path for hint in NON_LISTING_HINTS)


class _PhotoCollector:
    """Accumulates absolute, de-duplicated photo URLs."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.photos: list[str] = []
        self._seen: set[str] = set()

    def add(self, candidate: str | None, *, filter_assets: bool = False) -> None:
        if not isinstance(candidate, str):
            return
        resolved = _absolute(candidate.strip(), self.url)
        if resolved is None or resolved in self._seen:
            return
        # Resolve first: a short relative path like ``/img/123.jpg`` becomes a full URL.
        if filter_assets and len(resolved) < 20:
            return
        if filter_assets and _is_non_listing_asset(resolved):
            return
        self._seen.add(resolved)
        self.photos.append(resolved)


def _collect_photos(url: str, parser: _PageParser, nodes: list[dict[str, Any]]) -> list[str]:
    collector = _PhotoCollector(url)

    # a. Open Graph images, in document order.
    for value in _meta_values(parser, "og:image", "og:image:secure_url"):
        collector.add(value)

    # b. JSON-LD "image" values (strings, objects, lists, one level of @graph).
    for node in nodes:
        for value in _string_list(node.get("image")):
            collector.add(value)

    # c. Plain <img> tags, dropping obvious page chrome and tiny values.
    for value in parser.images:
        collector.add(value, filter_assets=True)

    return collector.photos[:MAX_PHOTOS]


def extract_detail(html: str, url: str) -> ListingDetail:
    """Extract a listing's detail fields from ``html`` fetched from ``url``."""
    parser = _parse(html)
    nodes = _json_ld_nodes(html)

    ordered = _ordered_nodes(nodes)
    description_text = strip_html(_description(parser, ordered))[:MAX_DESCRIPTION] or None
    title = _ld_title(ordered) or parser.title or None
    text = parser.text
    _, area_land = parse_areas_from_text(description_text)

    return ListingDetail(
        description=description_text,
        photos=_collect_photos(url, parser, nodes),
        condo_fee=_fee(text, CONDO_RE),
        iptu=_fee(text, IPTU_RE),
        area_land=area_land,
        title=title or None,
    )


def _ordered_nodes(nodes: list[dict]) -> list[dict]:
    def is_listing(node: dict) -> bool:
        value = node.get("@type")
        if isinstance(value, list):
            return "RealEstateListing" in value
        return value == "RealEstateListing"

    listing = next((node for node in nodes if is_listing(node)), None)
    return ([listing] if listing else []) + nodes


def _description(parser: _PageParser, ordered: list[dict]) -> str:
    """JSON-LD description, falling back to the meta tags when it is empty."""
    ld_description = next(
        (
            str(node["description"])
            for node in ordered
            if isinstance(node.get("description"), str) and strip_html(node["description"])
        ),
        "",
    )
    if strip_html(ld_description):
        return ld_description
    fallbacks = _meta_values(parser, "description") + _meta_values(parser, "og:description")
    return next((value for value in fallbacks if strip_html(value)), "")


def _ld_title(ordered: list[dict]) -> str:
    return next(
        (
            clean_text(node["name"])
            for node in ordered
            if isinstance(node.get("name"), str) and clean_text(node["name"])
        ),
        "",
    )


def _fee(text: str, pattern: re.Pattern[str]) -> Decimal | None:
    match = pattern.search(text)
    return parse_decimal(match.group(1)) if match else None


def _one_shot_get(
    url: str, settings: Settings, transport: httpx2.BaseTransport | None = None
) -> httpx2.Response:
    """Fetch without a caller-owned client, bounding the body while the client is open."""
    with httpx2.Client(
        headers={
            "User-Agent": settings.user_agent,
            "Accept-Language": "pt-BR,pt;q=0.9",
        },
        follow_redirects=False,
        timeout=getattr(settings, "request_timeout", 40.0),
        transport=transport if transport is not None else PinnedTransport(),
        event_hooks=guarded_event_hooks(),
    ) as client:
        with stream_with_redirects(client, "GET", url) as response:
            status = response.status_code
            if status != 200:
                return httpx2.Response(status, request=response.request, content=b"")
            if not _textual(response.headers.get("content-type", "")):
                raise DetailFetchError(f"non-html response for {url}")
            try:
                body = read_bounded(response, DETAIL_MAX_BYTES)
            except BodyLimitExceeded:
                raise DetailFetchError(
                    f"response exceeds {DETAIL_MAX_BYTES} bytes for {url}"
                ) from None
            headers = [
                (key, value)
                for key, value in response.headers.raw
                if key.lower()
                not in {b"content-encoding", b"content-length", b"transfer-encoding"}
            ]
            return httpx2.Response(status, headers=headers, content=body, request=response.request)


def _textual(content_type: str) -> bool:
    """Only parse HTML/text; a PDF/image response is not a listing page."""
    media_type = content_type.split(";", 1)[0].strip().lower()
    return not media_type or media_type.startswith("text/") or media_type in {
        "application/xhtml+xml",
        "application/xml",
    }


def _read_limited(client: httpx2.Client, url: str) -> tuple[str, str]:
    """Read a listing page with a hard byte cap, following redirects through the client."""
    try:
        with stream_with_redirects(client, "GET", url) as response:
            if response.status_code != 200:
                raise DetailFetchError(
                    f"HTTP {response.status_code} for {url}", status=response.status_code
                )
            if not _textual(response.headers.get("content-type", "")):
                raise DetailFetchError(f"non-html response for {url}")
            try:
                body = read_bounded(response, DETAIL_MAX_BYTES)
            except BodyLimitExceeded:
                raise DetailFetchError(
                    f"response exceeds {DETAIL_MAX_BYTES} bytes for {url}"
                ) from None
            return (
                body.decode(response.encoding or "utf-8", errors="replace"),
                str(response.url),
            )
    except DetailFetchError:
        raise
    except httpx2.HTTPError as exc:
        raise DetailFetchError(f"failed to fetch {url}: {exc}") from exc


def fetch_detail(
    url: str, settings: Settings, client: httpx2.Client | None = None
) -> ListingDetail:
    """Fetch ``url`` and return its :class:`ListingDetail`."""
    # Listing URLs come from scraped markup: refuse private/reserved targets even before the
    # HTTP client (whose request hook re-checks every redirect hop) opens a socket.
    validate_outbound_url(url)
    # ``client`` lets the web app reuse one keep-alive pool; tests use the one-shot path.
    if client is not None and hasattr(client, "stream"):
        text, final_url = _read_limited(client, url)
    else:
        try:
            if client is not None:
                response = client.get(url)
            else:
                response = _one_shot_get(url, settings)
        except httpx2.HTTPError as exc:
            raise DetailFetchError(f"failed to fetch {url}: {exc}") from exc
        if response.status_code != 200:
            raise DetailFetchError(
                f"HTTP {response.status_code} for {url}", status=response.status_code
            )
        if not _textual(response.headers.get("content-type", "")):
            raise DetailFetchError(f"non-html response for {url}")
        if len(getattr(response, "content", b"")) > DETAIL_MAX_BYTES:
            raise DetailFetchError(f"response exceeds {DETAIL_MAX_BYTES} bytes for {url}")
        text = response.text
        final_url = str(response.url)
    return extract_detail(text, final_url)


__all__ = [
    "DetailError",
    "DetailFetchError",
    "ListingDetail",
    "extract_detail",
    "fetch_detail",
]
