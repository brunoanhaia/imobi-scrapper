"""Parser contract tests for the browser-driven portals (fixtures, no network)."""

from __future__ import annotations

import logging
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from playwright.sync_api import Error as PlaywrightError
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from imovel.browser import BrowserClient, _block_heavy_assets
from imovel.sources.navent_html import NaventScraper, _card_of
from imovel.sources.olx_html import OlxScraper
from imovel.sources.zap_group_html import ZapGroupScraper

from .conftest import make_spec

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def zap_scraper(settings, criteria):
    spec = make_spec(
        "zap_group_html",
        {"host": "https://www.vivareal.com.br", "city_path": "venda/sp/rio-claro"},
    )
    return ZapGroupScraper(spec, criteria, settings, client=None)  # type: ignore[arg-type]


@pytest.fixture
def navent_scraper(settings, criteria):
    spec = make_spec(
        "navent_html",
        {"host": "https://www.imovelweb.com.br", "city_path": "imoveis-venda-rio-claro-sp.html"},
    )
    return NaventScraper(spec, criteria, settings, client=None)  # type: ignore[arg-type]


@pytest.fixture
def olx_scraper(settings, criteria):
    spec = make_spec(
        "olx_html",
        {"host": "https://www.olx.com.br", "sale_path": "imoveis/venda/estado-sp/rio-claro"},
    )
    return OlxScraper(spec, criteria, settings, client=None)  # type: ignore[arg-type]


def _cards(name: str, selector: str):
    tree = HTMLParser((FIXTURES / name).read_text(encoding="utf-8"))
    return tree.css(selector)


class _FakeRoute:
    """Minimal Playwright route stand-in for the resource-blocking predicate."""

    def __init__(self, resource_type: str) -> None:
        """Store the resource type being requested."""
        self.request = SimpleNamespace(resource_type=resource_type)
        self.action: str | None = None

    def abort(self) -> None:
        """Record that the route was aborted."""
        self.action = "abort"

    def continue_(self) -> None:
        """Record that the route was continued."""
        self.action = "continue"


@pytest.mark.parametrize(
    ("resource_type", "expected"),
    [
        ("image", "abort"),
        ("media", "abort"),
        ("font", "abort"),
        ("document", "continue"),
        ("script", "continue"),
        ("xhr", "continue"),
    ],
)
def test_blocks_only_heavy_resources(resource_type, expected):
    """Only image/media/font requests are aborted; DOM resources continue."""
    route = _FakeRoute(resource_type)
    _block_heavy_assets(route)
    assert route.action == expected


def test_zap_group_card(zap_scraper):
    """Zap group card."""
    cards = _cards("vivareal.html", '[data-cy="rp-property-cd"]')
    raw = zap_scraper._parse_card(cards[0], zap_scraper.zap_config)

    assert raw is not None
    assert raw.external_id == "2909800749"  # from "-id-<digits>" in the URL
    assert raw.property_type == "house"
    assert raw.city == "Rio Claro"
    assert raw.neighborhood == "Jardim Vila Bela"
    assert raw.price == Decimal("1300000")
    assert raw.area_usable == Decimal("160")
    assert raw.bedrooms == 3
    assert raw.bathrooms == 4
    assert raw.parking == 6
    assert raw.photos


def test_zap_group_card_with_iptu(zap_scraper):
    """Zap group card with iptu."""
    cards = _cards("vivareal.html", '[data-cy="rp-property-cd"]')
    raw = zap_scraper._parse_card(cards[1], zap_scraper.zap_config)

    assert raw is not None
    assert raw.price == Decimal("420000")
    assert raw.iptu == Decimal("211")


def test_zap_group_skips_other_cities(zap_scraper):
    """Zap group skips other cities."""
    cards = _cards("vivareal.html", '[data-cy="rp-property-cd"]')
    html = cards[0].html.replace("Jardim Vila Bela, Rio Claro", "Centro, Araras")
    foreign = HTMLParser(html).css_first('[data-cy="rp-property-cd"]')

    assert zap_scraper._parse_card(foreign, zap_scraper.zap_config) is None


def test_navent_card(navent_scraper):
    """Navent card."""
    prices = _cards("imovelweb.html", '[data-qa="POSTING_CARD_PRICE"]')
    card = _card_of(prices[1])
    raw = navent_scraper._parse_card(card, prices[1], navent_scraper.navent_config)

    assert raw is not None
    assert raw.external_id == "3043144262"
    assert raw.property_type == "apartment"
    assert raw.neighborhood == "Chácara Lusa"
    assert raw.city == "Rio Claro"
    assert raw.price == Decimal("155000")
    assert raw.area_usable == Decimal("42")
    assert raw.bedrooms == 2
    assert raw.bathrooms == 1
    assert raw.parking == 1
    assert raw.url.startswith("https://www.imovelweb.com.br/propriedades/")


def test_navent_url_pagination(navent_scraper):
    """Navent url pagination."""
    assert navent_scraper._page_url(1).endswith("imoveis-venda-rio-claro-sp.html")
    assert navent_scraper._page_url(3).endswith("imoveis-venda-rio-claro-sp-pagina-3.html")


def test_olx_card(olx_scraper):
    """Olx card."""
    cards = _cards("olx.html", "section.olx-adcard")
    raw = olx_scraper._parse_card(cards[0], olx_scraper.olx_config)

    assert raw is not None
    assert raw.external_id == "1552930444"
    assert raw.property_type == "apartment"
    assert raw.city == "Rio Claro"
    assert raw.neighborhood == "Zona Central"
    assert raw.price == Decimal("220000")
    assert raw.condo_fee == Decimal("500")
    assert raw.area_usable == Decimal("50")
    assert raw.bedrooms == 2
    assert raw.bathrooms == 1
    assert raw.parking == 1
    assert raw.url.endswith("1552930444")


def test_olx_skips_other_cities(olx_scraper):
    """Olx skips other cities."""
    cards = _cards("olx.html", "section.olx-adcard")
    html = cards[0].html.replace("Rio Claro, Zona Central", "Araras, Centro")
    foreign = HTMLParser(html).css_first("section.olx-adcard")

    assert olx_scraper._parse_card(foreign, olx_scraper.olx_config) is None


class _PrivateRoute:
    def __init__(self, url: str, resource_type: str = "xhr") -> None:
        self.request = SimpleNamespace(url=url, resource_type=resource_type)
        self.action: str | None = None

    def abort(self) -> None:
        self.action = "abort"

    def continue_(self) -> None:
        self.action = "continue"


def test_browser_blocks_a_private_subresource(settings):
    """Browser blocks a private subresource."""
    client = BrowserClient(settings)
    route = _PrivateRoute("http://169.254.169.254/latest/meta-data/")

    client._guard_request(route)

    assert route.action == "abort"


def test_browser_allows_a_data_uri_subresource(settings):
    """Browser allows a data uri subresource."""
    client = BrowserClient(settings)
    route = _PrivateRoute("data:image/png;base64,AAAA", resource_type="document")

    client._guard_request(route)

    assert route.action == "continue"
class _FakeContext:
    def add_init_script(self, *_args: object) -> None:
        """Accept the anti-automation init script."""

    def route(self, *_args: object) -> None:
        """Accept the resource-blocking route."""

    def new_page(self) -> SimpleNamespace:
        """Return a page placeholder; the test never navigates."""
        return SimpleNamespace()

    def close(self) -> None:
        """Close the fake context."""


class _FakeBrowser:
    def new_context(self, **_kwargs: object) -> _FakeContext:
        """Return a fresh fake context."""
        return _FakeContext()

    def close(self) -> None:
        """Close the fake browser."""


class _FakeChromium:
    def __init__(self, calls: list[bool]) -> None:
        """Record every ``chromium_sandbox`` value asked for."""
        self.calls = calls

    def launch(self, **kwargs: object) -> _FakeBrowser:
        """Fail once when the sandbox is requested, mimicking this container."""
        sandbox = bool(kwargs["chromium_sandbox"])
        self.calls.append(sandbox)
        if sandbox:
            raise PlaywrightError("Chromium sandbox is unavailable")
        return _FakeBrowser()


class _FakePlaywright:
    def __init__(self, calls: list[bool]) -> None:
        """Store the launch log shared with the fake Chromium."""
        self.chromium = _FakeChromium(calls)

    def stop(self) -> None:
        """Stop the fake driver."""


class _FakeSyncPlaywright:
    def __init__(self, calls: list[bool]) -> None:
        """Store the launch log shared with the fake browser."""
        self.calls = calls

    def start(self) -> _FakePlaywright:
        """Return a driver using the shared launch log."""
        return _FakePlaywright(self.calls)


def test_sandbox_fallback_is_remembered_for_the_process(settings, monkeypatch, caplog):
    """The kernel setting is process-wide: fail once, then launch without the sandbox."""
    monkeypatch.setattr(BrowserClient, "_sandbox_unavailable", False)
    calls: list[bool] = []
    monkeypatch.setattr("imovel.browser.sync_playwright", lambda: _FakeSyncPlaywright(calls))

    with caplog.at_level(logging.WARNING, logger="imovel.browser"):
        with BrowserClient(settings):
            pass
        with BrowserClient(settings):
            pass

    assert calls == [True, False, False]
    assert sum("sandbox" in record.message.lower() for record in caplog.records) == 1


def test_navent_card_of_rejects_a_shared_multi_price_container():
    """Climbing must not stop at a grid container holding several card prices."""
    html = (
        '<div id="grid">'
        '<div data-qa="POSTING_CARD_DESCRIPTION"></div>'
        '<div data-qa="POSTING_CARD_GALLERY"></div>'
        '<div data-qa="POSTING_CARD_PRICE">1</div>'
        '<div data-qa="POSTING_CARD_PRICE">2</div>'
        "</div>"
    )
    prices = HTMLParser(html).css('[data-qa="POSTING_CARD_PRICE"]')
    assert _card_of(prices[0]) is None


def test_navent_area_supports_m2_and_decimal_comma():
    """m2 is accepted and ``120,500`` is read as a decimal area, not 120500."""
    from imovel.sources.navent_html import _area

    assert _area("120,500 m2") == Decimal("120.5")
    assert _area("42m²") == Decimal("42")


def test_olx_details_do_not_overwrite_with_none(olx_scraper):
    """A later detail without a number must not clear a value already found."""
    html = (
        '<section class="olx-adcard">'
        '<div class="olx-adcard__detail" aria-label="2 quartos"></div>'
        '<div class="olx-adcard__detail" aria-label="quartos"></div>'
        "</section>"
    )
    card = HTMLParser(html).css_first("section.olx-adcard")
    assert olx_scraper._details(card) == {"bedrooms": 2}


def test_browser_html_error_keeps_the_http_status(settings):
    """A >=400 navigation surfaces the HTTP status on the raised HttpError."""
    from imovel.browser import HttpError

    client = BrowserClient(settings)

    class FakePage:
        def goto(self, *_args, **_kwargs):
            return SimpleNamespace(status=403)

    client._page = FakePage()
    client._throttle = SimpleNamespace(wait=lambda url: None)
    with pytest.raises(HttpError) as info:
        client.html("https://example.com/imoveis")
    assert info.value.status == 403
