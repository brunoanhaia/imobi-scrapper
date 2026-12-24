"""Parser contract tests: saved fixtures, no network."""

from __future__ import annotations

import json
import logging
from decimal import Decimal
from pathlib import Path

import pytest

from imovel.sources.imoview_api import ImoviewScraper
from imovel.sources.json_ld import JsonLdConfig, JsonLdScraper, extract_real_estate_listing
from imovel.sources.kenlo_api import KenloScraper

from .conftest import make_spec

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def json_ld_scraper(settings, criteria):
    spec = make_spec(
        "json_ld",
        {
            "host": "https://www.chavesnamao.com.br",
            "sale_paths": ["casas-a-venda/sp-rio-claro"],
            "city": "Rio Claro",
        },
    )
    return JsonLdScraper(spec, criteria, settings, client=None)  # type: ignore[arg-type]


@pytest.fixture
def imoview_scraper(settings, criteria):
    spec = make_spec(
        "imoview_api",
        {"host": "https://www.xaviercamargo.com.br", "city": "Rio Claro", "city_code": 2},
    )
    return ImoviewScraper(spec, criteria, settings, client=None)  # type: ignore[arg-type]


def test_json_ld_extracts_real_estate_listing():
    """Json ld extracts real estate listing."""
    html = (FIXTURES / "chavesnamao.html").read_text(encoding="utf-8")
    listing = extract_real_estate_listing(html)

    assert listing is not None
    assert listing["offers"]["numberOfItems"] == 2
    assert len(listing["offers"]["itemListElement"]) == 2


def test_json_ld_parse_offer_maps_fields(json_ld_scraper):
    """Json ld parse offer maps fields."""
    html = (FIXTURES / "chavesnamao.html").read_text(encoding="utf-8")
    offers = extract_real_estate_listing(html)["offers"]["itemListElement"]
    config = json_ld_scraper.json_ld_config

    first = json_ld_scraper._parse_offer(offers[0], config)
    assert first is not None
    assert first.external_id == "11111111"
    assert first.price == Decimal("450000")
    assert first.property_type == "house"
    assert first.neighborhood == "Jardim Claret"
    assert first.city == "Rio Claro"
    assert first.address == "Rua 14, 1000"
    assert first.area_usable == Decimal("120")
    assert first.area_land == Decimal("250")  # taken from the description
    assert first.bedrooms == 3
    assert first.bathrooms == 2
    assert first.parking == 2
    assert len(first.photos) == 2
    assert first.advertiser == "Imobiliária Teste"


def test_json_ld_skips_other_cities(json_ld_scraper):
    """Json ld skips other cities."""
    html = (FIXTURES / "chavesnamao.html").read_text(encoding="utf-8")
    offers = extract_real_estate_listing(html)["offers"]["itemListElement"]

    second = json_ld_scraper._parse_offer(offers[1], json_ld_scraper.json_ld_config)
    assert second is None


def test_json_ld_stops_at_the_reported_page_count(json_ld_scraper, monkeypatch):
    """Json ld stops at the reported page count."""
    pages: list[int] = []

    def fake_page(_path: str, page: int):
        pages.append(page)
        return [{} for _ in range(30)], 61

    monkeypatch.setattr(json_ld_scraper, "_fetch_page", fake_page)
    list(json_ld_scraper._fetch_path("casas-a-venda/sp-rio-claro", json_ld_scraper.json_ld_config))

    assert pages == [1, 2, 3]
    # The reported count avoids the extra request, but a full last page stays partial.
    assert json_ld_scraper.complete is False


def test_json_ld_short_last_page_completes_the_run(json_ld_scraper, monkeypatch):
    """Json ld short last page completes the run."""
    pages: list[int] = []

    def fake_page(_path: str, page: int):
        pages.append(page)
        count = 30 if page == 1 else 20
        return [{"url": f"https://example.com/{page}-{index}"} for index in range(count)], 50

    monkeypatch.setattr(json_ld_scraper, "_fetch_page", fake_page)
    list(json_ld_scraper._fetch_path("casas-a-venda/sp-rio-claro", json_ld_scraper.json_ld_config))

    assert pages == [1, 2]
    assert json_ld_scraper.complete is True


def test_json_ld_without_a_reported_total_stops_on_an_empty_page(json_ld_scraper, monkeypatch):
    """Json ld without a reported total stops on an empty page."""
    pages: list[int] = []

    def fake_page(_path: str, page: int):
        pages.append(page)
        return ([{} for _ in range(30)] if page == 1 else []), None

    monkeypatch.setattr(json_ld_scraper, "_fetch_page", fake_page)
    list(json_ld_scraper._fetch_path("casas-a-venda/sp-rio-claro", json_ld_scraper.json_ld_config))

    assert pages == [1, 2]
    assert json_ld_scraper.complete is False


def test_imoview_parse_item_maps_fields(imoview_scraper):
    """Imoview parse item maps fields."""
    payload = json.loads((FIXTURES / "xavier.json").read_text(encoding="utf-8"))

    first = imoview_scraper._parse_item(payload["lista"][0])
    assert first is not None
    assert first.external_id == "25979"
    assert first.url.endswith("/imovel/casa-a-venda-com-3-quartos-no-diario-ville-rio-claro-sp/25979")
    assert first.price == Decimal("520000")
    assert first.area_usable == Decimal("100")
    assert first.area_land == Decimal("160")
    assert first.bedrooms == 3
    assert first.bathrooms == 2
    assert first.parking == 2
    assert first.property_type == "house"
    assert len(first.photos) == 2
    assert first.condo_fee is None  # zero condo fee is normalized to None


def test_imoview_skips_other_cities(imoview_scraper):
    """Imoview skips other cities."""
    payload = json.loads((FIXTURES / "xavier.json").read_text(encoding="utf-8"))
    assert imoview_scraper._parse_item(payload["lista"][1]) is None


@pytest.fixture
def kenlo_scraper(settings, criteria):
    spec = make_spec(
        "kenlo_api",
        {
            "host": "https://www.pecini.com.br",
            "city": "Rio Claro",
            "city_path": "rio-claro",
        },
    )
    return KenloScraper(spec, criteria, settings, client=None)  # type: ignore[arg-type]


def test_zero_values_become_none():
    """Zero values become none."""
    from imovel.sources.base import RawListing

    raw = RawListing(
        external_id="1",
        url="https://example.com/1",
        price=Decimal("0"),
        area_usable=Decimal("0"),
        area_land=Decimal("0"),
        condo_fee=Decimal("0"),
    )
    assert raw.price is None
    assert raw.area_usable is None
    assert raw.area_land is None
    assert raw.condo_fee is None


def test_kenlo_parse_item_maps_fields(kenlo_scraper):
    """Kenlo parse item maps fields."""
    payload = json.loads((FIXTURES / "kenlo.json").read_text(encoding="utf-8"))

    first = kenlo_scraper._parse_item(payload["data"][0])
    assert first is not None
    assert first.external_id == "CA4392-PFG"
    assert first.url.endswith("/imovel/casa-rio-claro-3-quartos-115-m/CA4392-PFG")
    assert first.price == Decimal("310000")
    assert first.area_usable == Decimal("115")
    assert first.area_land == Decimal("250")  # parsed from the HTML description
    assert first.bedrooms == 3
    assert first.bathrooms == 2
    assert first.parking == 1
    assert first.property_type == "house"
    assert first.neighborhood == "Jardim Novo II"
    assert len(first.photos) == 2


def test_kenlo_skips_other_cities(kenlo_scraper):
    """Kenlo skips other cities."""
    payload = json.loads((FIXTURES / "kenlo.json").read_text(encoding="utf-8"))
    assert kenlo_scraper._parse_item(payload["data"][1]) is None


def test_json_ld_tolerates_unexpected_shapes():
    """Json ld tolerates unexpected shapes."""
    html = """
    <SCRIPT TYPE="application/ld+json">
    {"@type":"RealEstateListing","offers":{"numberOfItems":1,"itemListElement":[{
      "url":"https://example.com/imovel/1",
      "itemOffered":{"@type":["House","Thing"],"address":"Rua 1",
                     "offeredBy":"Imobiliária","floorSize":{"value":120}}
    }]}}
    </SCRIPT>
    """
    listing = extract_real_estate_listing(html)
    assert listing is not None
    offer = listing["offers"]["itemListElement"][0]
    # The parser must not crash on a string address or a list @type.
    scraper = JsonLdScraper.__new__(JsonLdScraper)
    scraper.log = logging.getLogger("test-json-ld")
    config = JsonLdConfig(host="https://example.com", sale_paths=["x"])
    raw = JsonLdScraper._parse_offer(scraper, offer, config)
    assert raw is not None
    assert raw.property_type == "house"
    assert raw.area_usable == Decimal("120")


def test_json_ld_rejects_a_non_dict_offers_shape():
    """Json ld rejects a non dict offers shape."""
    from types import SimpleNamespace

    scraper = JsonLdScraper.__new__(JsonLdScraper)
    html = (
        '<script type="application/ld+json">'
        '{"@type":"RealEstateListing","offers":[]}</script>'
    )
    scraper.client = SimpleNamespace(get=lambda _url: SimpleNamespace(text=html))
    scraper.log = logging.getLogger("test-json-ld")
    scraper._page_url = lambda path, page: "https://example.com/x"
    assert scraper._fetch_page("x", 1) == ([], None)


def test_generic_html_without_page_param_fetches_only_one_page(settings, criteria, monkeypatch):
    """Generic html without page param fetches only one page."""
    from imovel.sources.generic_html import GenericHtmlScraper

    spec = make_spec(
        "generic_html",
        {
            "host": "https://example.com",
            "sale_paths": ["venda"],
            "selectors": {"card": "div", "title": "h2", "price": ".p", "link": "a"},
        },
    )
    scraper = GenericHtmlScraper(spec, criteria, settings, client=None)
    calls: list[int] = []

    def fake_page(_path, page, _config):
        calls.append(page)
        return [object() for _ in range(12)]

    monkeypatch.setattr(scraper, "_fetch_page", fake_page)
    monkeypatch.setattr(scraper, "_parse_card", lambda _card: None)
    list(scraper.fetch())

    assert calls == [1]
    assert scraper.complete is False


def test_navent_page_url_stops_when_the_city_path_cannot_be_paginated(settings, criteria):
    """Navent page url stops when the city path cannot be paginated."""
    from imovel.sources.navent_html import NaventScraper

    spec = make_spec(
        "navent_html", {"host": "https://example.com", "city_path": "imoveis-venda-rio-claro"}
    )
    scraper = NaventScraper(spec, criteria, settings, client=None)
    assert scraper._page_url(1) is not None
    assert scraper._page_url(2) is None


def test_generic_html_empty_second_page_completes_the_run(settings, criteria, monkeypatch):
    """Generic html empty second page completes the run."""
    from imovel.sources.generic_html import GenericHtmlScraper

    spec = make_spec(
        "generic_html",
        {
            "host": "https://example.com",
            "sale_paths": ["venda"],
            "page_param": "pagina",
            "selectors": {"card": "div", "title": "h2", "price": ".p", "link": "a"},
        },
    )
    scraper = GenericHtmlScraper(spec, criteria, settings, client=None)
    calls: list[int] = []

    def fake_page(_path, page, _config):
        calls.append(page)
        return [object() for _ in range(12)] if page == 1 else []

    monkeypatch.setattr(scraper, "_fetch_page", fake_page)
    monkeypatch.setattr(scraper, "_parse_card", lambda _card: None)
    list(scraper.fetch())

    assert calls == [1, 2]
    assert scraper.complete is True


def test_empty_results_ignores_hidden_markers_and_hidden_text():
    """Empty results ignores hidden markers and hidden text."""
    from selectolax.lexbor import LexborHTMLParser

    from imovel.sources.base import empty_results

    hidden = LexborHTMLParser(
        '<body><div class="no-results" hidden>Nenhum imóvel encontrado</div>'
        '<p style="display:none">nenhum resultado encontrado</p></body>'
    )
    visible = LexborHTMLParser(
        '<body><div class="no-results">Nenhum imóvel encontrado</div></body>'
    )
    text_only = LexborHTMLParser("<body><p>0 imóveis encontrados</p></body>")

    assert empty_results(hidden) is False
    assert empty_results(visible) is True
    assert empty_results(text_only) is True


def test_json_ld_script_scan_handles_malformed_repeated_openings():
    """Json ld script scan handles malformed repeated openings."""
    from imovel.sources.json_ld import extract_ld_blocks

    assert extract_ld_blocks("<script>" * 5000) == []


def test_kenlo_zero_counts_are_preserved():
    """Kenlo zero counts are preserved."""
    from imovel.sources.kenlo_api import _first_int

    assert _first_int([0, 0]) == 0
    assert _first_int(3) == 3
    assert _first_int(None) is None


def test_json_ld_malformed_offer_marks_the_run_incomplete():
    """A malformed offer makes the source incomplete so unseen listings survive."""
    scraper = JsonLdScraper.__new__(JsonLdScraper)
    scraper.complete = True
    scraper.log = logging.getLogger("test-json-ld")
    config = JsonLdConfig(host="https://example.com", sale_paths=["x"])
    list(scraper._parse_items([None, {"url": "https://example.com/1"}], config))

    assert scraper.complete is False


def test_json_ld_accepts_list_schema_type():
    """A JSON-LD @type list still identifies the RealEstateListing."""
    html = (
        '<script type="application/ld+json">'
        '{"@type": ["Product", "RealEstateListing"], "name": "Casa Lista"}'
        "</script>"
    )
    listing = extract_real_estate_listing(html)
    assert listing is not None
    assert listing["name"] == "Casa Lista"


def test_page_url_keeps_existing_query_and_uses_one_separator(settings, criteria):
    """Paths that already carry a query string must not get a slash before it."""
    from imovel.sources.zap_group_html import ZapGroupScraper

    zap_spec = make_spec(
        "zap_group_html",
        {
            "host": "https://www.vivareal.com.br",
            "city_path": "venda/sp/rio-claro?tipos=casa",
        },
    )
    zap = ZapGroupScraper(zap_spec, criteria, settings, client=None)
    assert zap._page_url(2) == (
        "https://www.vivareal.com.br/venda/sp/rio-claro?tipos=casa&pagina=2"
    )

    jl_spec = make_spec(
        "json_ld",
        {
            "host": "https://www.chavesnamao.com.br",
            "sale_paths": ["casas-a-venda?cidade=rio-claro"],
        },
    )
    jl = JsonLdScraper(jl_spec, criteria, settings, client=None)
    assert jl._page_url("casas-a-venda?cidade=rio-claro", 2) == (
        "https://www.chavesnamao.com.br/casas-a-venda?cidade=rio-claro&pg=2"
    )

    trailing_spec = make_spec(
        "zap_group_html",
        {
            "host": "https://www.vivareal.com.br",
            "city_path": "venda/sp/rio-claro?bairro=Centro/",
        },
    )
    trailing = ZapGroupScraper(trailing_spec, criteria, settings, client=None)
    assert trailing._page_url(1) == (
        "https://www.vivareal.com.br/venda/sp/rio-claro?bairro=Centro/"
    )
    assert trailing._page_url(2) == (
        "https://www.vivareal.com.br/venda/sp/rio-claro?bairro=Centro/&pagina=2"
    )

    jl_trailing_spec = make_spec(
        "json_ld",
        {
            "host": "https://www.chavesnamao.com.br",
            "sale_paths": ["casas-a-venda?bairro=Centro/"],
        },
    )
    jl_trailing = JsonLdScraper(jl_trailing_spec, criteria, settings, client=None)
    assert jl_trailing._page_url("casas-a-venda?bairro=Centro/", 1) == (
        "https://www.chavesnamao.com.br/casas-a-venda?bairro=Centro/"
    )
    assert jl_trailing._page_url("casas-a-venda?bairro=Centro/", 2) == (
        "https://www.chavesnamao.com.br/casas-a-venda?bairro=Centro/&pg=2"
    )


def test_empty_second_page_always_marks_zap_or_olx_incomplete(settings, criteria):
    """A no-card page never authorizes deactivation, even with a generic empty message."""
    from imovel.sources.olx_html import OlxScraper
    from imovel.sources.zap_group_html import ZapGroupScraper

    confirmed = "<html><body><p>Nenhum imóvel encontrado</p></body></html>"
    bare = "<html><body></body></html>"

    def run_zap(page2_html: str) -> bool:
        spec = make_spec(
            "zap_group_html",
            {
                "host": "https://www.vivareal.com.br",
                "city_path": "venda/sp/rio-claro",
                "items_per_page": 1,
            },
        )
        scraper = ZapGroupScraper(spec, criteria, settings, client=None)
        scraper.open_browser = lambda: None
        scraper.close_browser = lambda: None
        scraper.fetch_html = lambda url, wait_for=None, fresh=True: (
            '<div data-cy="rp-property-cd"></div>' if "pagina=" not in url else page2_html
        )
        list(scraper.fetch())
        return scraper.complete

    def run_olx(page2_html: str) -> bool:
        spec = make_spec(
            "olx_html",
            {
                "host": "https://www.olx.com.br",
                "sale_path": "imoveis/venda/estado-sp/rio-claro",
                "items_per_page": 1,
            },
        )
        scraper = OlxScraper(spec, criteria, settings, client=None)
        scraper.open_browser = lambda: None
        scraper.close_browser = lambda: None
        scraper.fetch_html = lambda url, wait_for=None, fresh=True: (
            '<section class="olx-adcard"></section>' if "o=" not in url else page2_html
        )
        list(scraper.fetch())
        return scraper.complete

    assert run_zap(confirmed) is False
    assert run_zap(bare) is False
    assert run_olx(confirmed) is False
    assert run_olx(bare) is False


def test_generic_html_photo_url_ignores_whitespace_src():
    """Whitespace-only src falls through to data-src instead of returning ``['']``."""
    from selectolax.lexbor import LexborHTMLParser

    from imovel.sources.generic_html import _photo_url

    node = LexborHTMLParser(
        '<div><img src="   " data-src=" https://example.com/ok.jpg "></div>'
    )
    assert _photo_url(node, "img") == ["https://example.com/ok.jpg"]
    blank = LexborHTMLParser('<div><img src="   "></div>')
    assert _photo_url(blank, "img") == []
