"""``zap_group_html`` scraper type: VivaReal and ZAP Imóveis (same OLX Group markup)."""
# Both portals render server-side once a real browser is used; plain HTTP gets a 403 because
# of the TLS fingerprint. Cards carry ``data-cy="rp-property-*"`` fields, which are much more
# stable than CSS-module class names.

from __future__ import annotations

import re
from collections.abc import Iterator
from decimal import Decimal
from typing import cast
from urllib.parse import urlsplit

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..normalize import (
    clean_text,
    external_id_from_url,
    guess_property_type,
    parse_area,
    parse_decimal,
    parse_int,
    same_city,
)
from . import register
from ._browser_scraper import BrowserScraper
from .base import Capabilities, RawListing, SourceConfig, empty_results

CARD_SELECTOR = '[data-cy="rp-property-cd"]'
CONDO_PATTERN = re.compile(r"(?i)cond\.?\s*(?:R\$\s*)?([\d.]+)")
IPTU_PATTERN = re.compile(r"(?i)iptu\s*(?:R\$\s*)?([\d.]+)")


def _field(card, key: str) -> str | None:
    node = card.css_first(f'[data-cy="rp-cardProperty-{key}-txt"]')
    return clean_text(node.text(strip=True)) if node is not None else None


class ZapGroupConfig(SourceConfig):
    city_path: str
    city: str = "Rio Claro"
    page_param: str = "pagina"
    items_per_page: int = 30


@register("zap_group_html")
class ZapGroupScraper(BrowserScraper):
    capabilities = Capabilities(needs_browser=True, items_per_page=30)
    config_model = ZapGroupConfig

    @property
    def zap_config(self) -> ZapGroupConfig:
        return cast(ZapGroupConfig, self.spec.config)

    def _page_url(self, page: int) -> str:
        config = self.zap_config
        path = config.city_path.strip("/")
        base = f"{self.config.host.rstrip('/')}/{path}"
        if "?" not in path:
            base += "/"
        if page <= 1:
            return base
        separator = "&" if "?" in base else "?"
        return f"{base}{separator}{config.page_param}={page}"

    def _mark_no_cards(self, tree, url: str, page: int) -> None:
        """An explicit empty-results marker confirms exhaustion; a bare empty page does not."""
        if not empty_results(tree):
            self.complete = False
        self.log.warning("no cards at %s (page %s)", url, page)

    def _page_items(self, cards, config: ZapGroupConfig) -> Iterator[RawListing]:
        for card in cards:
            raw = self._parse_card(card, config)
            if raw is not None:
                yield raw

    def fetch(self) -> Iterator[RawListing]:
        config = self.zap_config
        self.open_browser()
        try:
            for page in range(1, self.max_pages + 1):
                url = self._page_url(page)
                self.log.info("fetching %s", url)
                html = self.fetch_html(url, wait_for=CARD_SELECTOR)
                if html is None:
                    return
                tree = HTMLParser(html)
                cards = tree.css(CARD_SELECTOR)
                if not cards:
                    self._mark_no_cards(tree, url, page)
                    return
                yield from self._page_items(cards, config)
                if len(cards) < config.items_per_page:
                    return
            self.complete = False
        finally:
            self.close_browser()

    def _parse_card(self, card, config: ZapGroupConfig) -> RawListing | None:
        anchor = card.css_first('a[href*="/imovel/"]')
        if anchor is None:
            return None
        url = _card_url(anchor)
        if url is None:
            return None

        location = _field(card, "location") or ""
        city, neighborhood = _location(location)
        if not same_city(city, config.city):
            self.log.debug("skipping other city: %s", location)
            return None

        title = clean_text(anchor.attributes.get("title") or "")
        price, condo_fee, iptu = _card_price(_field(card, "price") or "")
        street = clean_text(_field(card, "street") or "") or None

        return RawListing(
            external_id=external_id_from_url(url),
            url=url,
            title=title,
            address=street,
            property_type=guess_property_type(title, url),
            city=city,
            neighborhood=neighborhood,
            price=price,
            condo_fee=condo_fee,
            iptu=iptu,
            area_usable=parse_area(_field(card, "propertyArea")),
            bedrooms=parse_int(_field(card, "bedroomQuantity")),
            bathrooms=parse_int(_field(card, "bathroomQuantity")),
            parking=parse_int(_field(card, "parkingSpacesQuantity")),
            photos=_card_photos(card)[:12],
        )


def _card_url(anchor) -> str | None:
    href = anchor.attributes.get("href") or ""
    if not href:
        return None
    return str(urlsplit(href)._replace(query="", fragment="").geturl())


def _location(location: str) -> tuple[str | None, str | None]:
    parts = [part.strip() for part in location.split(",") if part.strip()]
    if len(parts) >= 2 and len(parts[-1]) == 2 and parts[-1].isalpha():
        return parts[-2], parts[0] if len(parts) > 2 else None
    city = parts[-1] if parts else None
    neighborhood = parts[0] if len(parts) > 1 else None
    return city, neighborhood


def _card_price(text: str) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    lowered = text.lower()
    condo_match = CONDO_PATTERN.search(lowered)
    iptu_match = IPTU_PATTERN.search(lowered)
    price_text = CONDO_PATTERN.sub(" ", text)
    price_text = IPTU_PATTERN.sub(" ", price_text)
    price = None if "sob consulta" in lowered else parse_decimal(price_text)
    return (
        price,
        parse_decimal(condo_match.group(1)) if condo_match else None,
        parse_decimal(iptu_match.group(1)) if iptu_match else None,
    )


def _card_photos(card) -> list[str]:
    return [
        node.attributes.get("src") or ""
        for node in card.css("img")
        if (node.attributes.get("src") or "").startswith("http")
    ]


__all__ = ["ZapGroupConfig", "ZapGroupScraper"]
