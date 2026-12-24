"""Shared plumbing for scraper types that need a headless browser."""

from __future__ import annotations

from collections.abc import Iterator

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..browser import BrowserClient
from ..http import HttpError
from .base import RawListing, Scraper, empty_results


class BrowserScraper(Scraper):
    """Scraper that owns a Chromium instance for the duration of ``fetch``."""

    _browser: BrowserClient | None = None
    _browser_requests: int = 0
    _browser_failed: int = 0

    def open_browser(self) -> BrowserClient:
        self._browser = BrowserClient(self.settings)
        self._browser.__enter__()
        return self._browser

    def close(self) -> None:
        """Close the browser even when the caller stops iterating early."""
        self.close_browser()

    def close_browser(self) -> None:
        if self._browser is not None:
            self._browser_requests += self._browser.requests
            self._browser_failed += self._browser.failed
            self._browser.__exit__(None, None, None)
            self._browser = None

    def _fetch_card_pages(
        self, config: object, card_selector: str, items_per_page: int
    ) -> Iterator[RawListing]:
        """Open the browser, iterate card pages and always close it."""
        self.open_browser()
        try:
            yield from self._iter_card_pages(config, card_selector, items_per_page)
        finally:
            self.close_browser()

    def _load_page_cards(
        self, url: str, page: int, card_selector: str
    ) -> list | None:
        """Fetch a page and return its cards, or None when pagination stops here."""
        html = self.fetch_html(url, wait_for=card_selector)
        if html is None:
            return None
        tree = HTMLParser(html)
        cards = tree.css(card_selector)
        if cards:
            return cards
        if not empty_results(tree):
            self.complete = False
        self.log.warning("no cards at %s (page %s)", url, page)
        return None

    def _iter_card_pages(
        self, config: object, card_selector: str, items_per_page: int
    ) -> Iterator[RawListing]:
        """Iterate card pages; an unconfirmed empty page marks the run incomplete."""
        for page in range(1, self.max_pages + 1):
            url = self._page_url(page)  # type: ignore[attr-defined]
            if url is None:
                self.complete = False
                return
            self.log.info("fetching %s", url)
            cards = self._load_page_cards(url, page, card_selector)
            if cards is None:
                return
            for card in cards:
                raw = self._parse_card(card, config)  # type: ignore[attr-defined]
                if raw is not None:
                    yield raw
            if len(cards) < items_per_page:
                return
        self.complete = False

    def fetch_html(
        self, url: str, wait_for: str | None = None, fresh: bool = True
    ) -> str | None:
        """Rendered HTML, or ``None`` when the site refuses (WAF) — pagination just stops."""
        # Portals start returning 403 after a few pages; treating that as the end of the list
        # keeps the partial result instead of failing the whole source.
        if self._browser is None:
            raise RuntimeError("call open_browser() before fetch_html()")
        try:
            return self._browser.html(url, wait_for=wait_for, fresh=fresh)
        except HttpError as exc:
            self.complete = False
            self.log.warning("stopping pagination at %s: %s", url, exc)
            return None

    @property
    def requests(self) -> int:
        live = self._browser.requests if self._browser else 0
        return super().requests + self._browser_requests + live

    @property
    def failed_requests(self) -> int:
        live = self._browser.failed if self._browser else 0
        return super().failed_requests + self._browser_failed + live
