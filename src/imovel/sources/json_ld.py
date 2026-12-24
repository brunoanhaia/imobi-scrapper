"""``json_ld`` scraper type: reads schema.org ``RealEstateListing`` blocks."""
# Works on sites that server-render structured data (Chaves na Mão and most small portals).
# Pagination is a plain query parameter (``?pg=N``); the site caps around 99 pages, so callers
# should split large catalogs by property type (one ``sale_path`` per type).

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterator
from decimal import Decimal
from typing import Any, cast

from pydantic import Field

from ..normalize import (
    city_from_region,
    clean_text,
    external_id_from_url,
    guess_property_type,
    parse_area,
    parse_areas_from_text,
    parse_decimal,
    parse_int,
    property_type_from_schema,
    same_city,
)
from . import register
from .base import Capabilities, RawListing, Scraper, SourceConfig

SCHEMA_TYPE = "@type"
_SCRIPT_OPEN = re.compile(r"<script\b([^>]*)>", re.IGNORECASE)
_SCRIPT_CLOSE = re.compile(r"</script\s*>", re.IGNORECASE)


def extract_ld_blocks(html: str) -> list[Any]:
    """Collect JSON-LD blocks with a forward scan (linear even on malformed input)."""
    blocks: list[Any] = []
    pos = 0
    while True:
        opening = _SCRIPT_OPEN.search(html, pos)
        if opening is None:
            break
        closing = _SCRIPT_CLOSE.search(html, opening.end())
        if closing is None:
            break
        pos = closing.end()
        if "ld+json" not in opening.group(1).lower():
            continue
        try:
            blocks.append(json.loads(html[opening.end():closing.start()].strip()))
        except json.JSONDecodeError:
            continue
    return blocks


def _is_listing_type(node: dict) -> bool:
    """``@type`` may be a string or a list (e.g. ``["RealEstateListing", "Product"]``)."""
    value = node.get(SCHEMA_TYPE)
    if isinstance(value, list):
        return "RealEstateListing" in value
    return value == "RealEstateListing"


def _find_listing(block: object) -> dict | None:
    """Pull a RealEstateListing out of one JSON-LD block (top level or under @graph)."""
    candidates = block if isinstance(block, list) else [block]
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        if _is_listing_type(candidate):
            return candidate
        for node in candidate.get("@graph") or []:
            if isinstance(node, dict) and _is_listing_type(node):
                return node
    return None


def extract_real_estate_listing(html: str) -> dict | None:
    for block in extract_ld_blocks(html):
        found = _find_listing(block)
        if found is not None:
            return found
    return None


def _image_urls(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        url = value.get("url") or value.get("contentUrl")
        return [url] if url else []
    if isinstance(value, list):
        return [url for entry in value for url in _image_urls(entry)]
    return []


def _first_image(item: dict) -> list[str]:
    return _image_urls(item.get("image") or item.get("photos"))


def _area_value(value: object) -> object:
    """Read a plain area or a schema.org ``QuantitativeValue`` (``value``/``unitText``)."""
    if isinstance(value, dict):
        return value.get("value") or value.get("unitText")
    return value


class JsonLdConfig(SourceConfig):
    sale_paths: list[str] = Field(
        description="One path per listing (e.g. 'casas-a-venda/sp-rio-claro')."
    )
    page_param: str = "pg"
    city: str = "Rio Claro"
    items_per_page: int = 30


@register("json_ld")
class JsonLdScraper(Scraper):
    capabilities = Capabilities(items_per_page=30, server_side_price=False)
    config_model = JsonLdConfig

    @property
    def json_ld_config(self) -> JsonLdConfig:
        return cast(JsonLdConfig, self.spec.config)

    def fetch(self) -> Iterator[RawListing]:
        config = self.json_ld_config
        for path in config.sale_paths:
            yield from self._fetch_path(path, config)

    def _fetch_path(self, path: str, config: JsonLdConfig) -> Iterator[RawListing]:
        page = 1
        last_page = self.max_pages
        while page <= last_page:
            items, reported_total = self._fetch_page(path, page)
            if page == 1:
                last_page = self._page_limit(last_page, reported_total, config)
            if not items:
                if page == 1 or reported_total is None:
                    self.complete = False
                return
            yield from self._parse_items(items, config)
            if len(items) < config.items_per_page:
                return
            page += 1
        self.complete = False

    @staticmethod
    def _page_limit(last_page: int, total: int | None, config: JsonLdConfig) -> int:
        if total and config.items_per_page > 0:
            return min(last_page, max(1, math.ceil(total / config.items_per_page)))
        return last_page

    def _parse_items(self, items: list[dict], config: JsonLdConfig) -> Iterator[RawListing]:
        for offer in items:
            if not isinstance(offer, dict):
                self.complete = False
                continue
            raw = self._parse_offer(offer, config)
            if raw is not None:
                yield raw

    def _fetch_page(self, path: str, page: int) -> tuple[list[dict], int | None]:
        url = self._page_url(path, page)
        self.log.info("fetching %s", url)
        listing = extract_real_estate_listing(self.client.get(url).text)
        if listing is None:
            self.log.warning("no RealEstateListing JSON-LD found at %s", url)
            return [], None

        offers = listing.get("offers") or {}
        if not isinstance(offers, dict):
            self.log.warning("unexpected offers shape at %s", url)
            return [], None
        total = parse_int(offers.get("numberOfItems"))
        if page == 1:
            self.log.info("path %s reports %s listings", path, total)
        items = offers.get("itemListElement") or []
        return (items if isinstance(items, list) else []), total

    def _page_url(self, path: str, page: int) -> str:
        raw_path, separator, query = path.partition("?")
        normalized = f"{self.config.host.rstrip('/')}/{raw_path.strip('/')}"
        base = f"{normalized}?{query}" if separator else f"{normalized}/"
        if page <= 1:
            return base
        joiner = "&" if separator else "?"
        return f"{base}{joiner}{self.json_ld_config.page_param}={page}"

    def _identity(
        self, offer: dict, config: JsonLdConfig
    ) -> tuple[str, dict, str] | None:
        """URL, itemOffered and city, or ``None`` when the offer is unusable/foreign."""
        listed = offer.get("itemOffered") or {}
        listed = listed if isinstance(listed, dict) else {}
        url = offer.get("url") or listed.get("@id") or ""
        if not url:
            self.complete = False
            return None

        address = listed.get("address") or {}
        address = address if isinstance(address, dict) else {}
        city = city_from_region(address.get("addressRegion")) or config.city
        if not same_city(city, config.city):
            self.log.debug("skipping other city: %s", city)
            return None
        return url, listed, city

    def _measures(self, offer: dict, listed: dict, title: str) -> dict[str, object]:
        address = listed.get("address") or {}
        address = address if isinstance(address, dict) else {}
        size = listed.get("floorSize") or {}
        lot = listed.get("lotSize")
        text_usable, text_land = parse_areas_from_text(
            " ".join(filter(None, [title, offer.get("description") or ""]))
        )
        return {
            "area_usable": parse_area(_area_value(size)) or text_usable,
            "area_land": parse_area(_area_value(lot)) or text_land,
            "bedrooms": parse_int(listed.get("numberOfBedrooms")),
            "bathrooms": parse_int(listed.get("numberOfBathroomsTotal")),
            "parking": parse_int(listed.get("numberOfParkingSpaces")),
            "neighborhood": clean_text(address.get("addressLocality") or "") or None,
        }

    @staticmethod
    def _street(listed: dict) -> str | None:
        address = listed.get("address") or {}
        address = address if isinstance(address, dict) else {}
        street = clean_text(address.get("streetAddress") or "")
        if not street or "nao informado" in street.lower().replace("ã", "a"):
            return None
        return street

    def _parse_offer(self, offer: dict, config: JsonLdConfig) -> RawListing | None:
        identity = self._identity(offer, config)
        if identity is None:
            return None
        url, listed, city = identity

        title = self._title(offer, listed)
        raw = RawListing(
            external_id=external_id_from_url(url),
            url=url,
            title=title,
            description=clean_text(offer.get("description") or "") or None,
            property_type=property_type_from_schema(listed.get(SCHEMA_TYPE))
            or guess_property_type(title),
            city=city,
            address=self._street(listed),
            price=self._price(offer),
            advertiser=self._advertiser(offer),
            photos=_first_image(listed) or _first_image(offer),
            **self._measures(offer, listed, title),
        )
        if raw.price is None:
            self.log.debug("listing without price: %s", url)
        return raw

    @staticmethod
    def _title(offer: dict, listed: dict) -> str:
        return clean_text(offer.get("name") or listed.get("name") or "")

    @staticmethod
    def _price(offer: dict) -> Decimal | None:
        price = parse_decimal(offer.get("price"))
        return price if price and price > 0 else None

    @staticmethod
    def _advertiser(offer: dict) -> str | None:
        offered_by = offer.get("offeredBy") or {}
        offered_by = offered_by if isinstance(offered_by, dict) else {}
        return clean_text(offered_by.get("name") or "") or None


__all__ = [
    "JsonLdConfig",
    "JsonLdScraper",
    "extract_ld_blocks",
    "extract_real_estate_listing",
]

_ = Decimal  # keep import for type checkers reading annotations
