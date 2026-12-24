"""Generic listing-detail extraction: fixture-based, no network."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import httpx2
import pytest

from imovel import detail
from imovel.detail import (
    DETAIL_MAX_BYTES,
    DetailFetchError,
    ListingDetail,
    extract_detail,
    fetch_detail,
)
from imovel.netguard import OutboundURLRejected

FIXTURES = Path(__file__).parent / "fixtures"
DETAIL_URL = "https://www.chavesnamao.com.br/imovel/casa-jardim-claret-id-123456"


@pytest.fixture
def detail_html() -> str:
    return (FIXTURES / "detail_chavesnamao.html").read_text(encoding="utf-8")


def test_photos_follow_priority_order_and_deduplicate(detail_html):
    result = extract_detail(detail_html, DETAIL_URL)

    assert result.photos == [
        "https://www.chavesnamao.com.br/img/casa-fachada.jpg",
        "https://cdn.example.com/fotos/sala.jpg",
        "https://www.chavesnamao.com.br/fotos/quarto.jpg",
        "https://cdn.example.com/fotos/cozinha.jpg",
    ]


def test_json_ld_title_and_description_win_over_meta_tags(detail_html):
    result = extract_detail(detail_html, DETAIL_URL)

    assert result.title == "Casa com 3 quartos no Jardim Claret"
    assert result.description == (
        "Casa com 120m² construídos em terreno de 250m², a poucos minutos do centro."
    )


def test_non_listing_assets_are_excluded():
    html = """
    <html><body>
      <img src="https://cdn.example.com/static/logo-site.png">
      <img src="https://cdn.example.com/static/icon-share.png">
      <img src="https://cdn.example.com/static/sprite-set.png">
      <img src="https://cdn.example.com/static/avatar-user.png">
      <img src="https://cdn.example.com/static/placeholder.png">
      <img src="https://cdn.example.com/static/favicon.ico">
      <img src="https://cdn.example.com/static/banner-topo.png">
      <img src="https://cdn.example.com/fotos/sala-de-estar.jpg">
    </body></html>
    """

    result = extract_detail(html, DETAIL_URL)

    assert result.photos == ["https://cdn.example.com/fotos/sala-de-estar.jpg"]


def test_relative_photo_urls_are_resolved():
    html = '<html><body><img src="/fotos/sala-de-estar.jpg"></body></html>'

    result = extract_detail(html, DETAIL_URL)

    assert result.photos == ["https://www.chavesnamao.com.br/fotos/sala-de-estar.jpg"]


def test_description_falls_back_to_meta_tags_when_json_ld_is_absent():
    html = """
    <html><head>
      <meta name="description" content="<b>Casa ampla</b> com quintal e churrasqueira.">
      <meta property="og:description" content="Descrição do Open Graph.">
    </head><body></body></html>
    """

    result = extract_detail(html, DETAIL_URL)

    assert result.description == "Casa ampla com quintal e churrasqueira."


def test_description_falls_back_to_og_description():
    html = """
    <html><head>
      <meta property="og:description" content="Apartamento reformado perto do centro.">
    </head><body></body></html>
    """

    result = extract_detail(html, DETAIL_URL)

    assert result.description == "Apartamento reformado perto do centro."


def test_condo_fee_and_iptu_are_extracted(detail_html):
    result = extract_detail(detail_html, DETAIL_URL)

    assert result.condo_fee == Decimal("450")
    assert result.iptu == Decimal("1200")


def test_land_area_comes_from_prose(detail_html):
    result = extract_detail(detail_html, DETAIL_URL)

    assert result.area_land == Decimal("250")


def test_photos_are_capped_at_thirty():
    images = "".join(
        f'<img src="https://cdn.example.com/fotos/imovel-{index:02d}.jpg">' for index in range(40)
    )
    html = f"<html><body>{images}</body></html>"

    result = extract_detail(html, DETAIL_URL)

    assert len(result.photos) == 30
    assert result.photos[0].endswith("imovel-00.jpg")
    assert result.photos[-1].endswith("imovel-29.jpg")


def test_minimal_html_returns_empty_detail():
    result = extract_detail("<html><body><p>Nada aqui</p></body></html>", DETAIL_URL)

    assert result == ListingDetail()


def test_malformed_html_does_not_raise():
    html = '<html><head><title>Quebrado<meta property="og:image" content=></head><body><p>IPTU'

    result = extract_detail(html, DETAIL_URL)

    assert isinstance(result, ListingDetail)


def test_fetch_detail_returns_extracted_detail(monkeypatch, settings, detail_html):
    calls = {}

    def fake_get(url, _settings):
        calls["url"] = url
        return SimpleNamespace(
            status_code=200,
            text=detail_html,
            headers={"content-type": "text/html"},
            url=DETAIL_URL,
        )

    monkeypatch.setattr(detail, "_one_shot_get", fake_get)

    result = fetch_detail(DETAIL_URL, settings)

    assert result.title == "Casa com 3 quartos no Jardim Claret"
    assert calls["url"] == DETAIL_URL


def test_one_shot_get_sends_the_expected_headers(settings):
    seen = {}

    def handler(request):
        seen["user_agent"] = request.headers["User-Agent"]
        seen["language"] = request.headers["Accept-Language"]
        return httpx2.Response(200, text="ok")

    response = detail._one_shot_get(
        DETAIL_URL, settings, transport=httpx2.MockTransport(handler)
    )

    assert response.text == "ok"
    assert seen["user_agent"] == settings.user_agent
    assert seen["language"] == "pt-BR,pt;q=0.9"


def test_fetch_detail_reuses_the_provided_client(settings, detail_html):
    """When a client is given, fetch_detail must use it instead of httpx2.get."""
    class FakeClient:
        def __init__(self) -> None:
            self.urls: list[str] = []

        def get(self, url: str):
            self.urls.append(url)
            return SimpleNamespace(
                status_code=200,
                text=detail_html,
                headers={"content-type": "text/html"},
                url=DETAIL_URL,
            )

    client = FakeClient()
    result = fetch_detail(DETAIL_URL, settings, client=client)  # type: ignore[arg-type]

    assert result.title == "Casa com 3 quartos no Jardim Claret"
    assert client.urls == [DETAIL_URL]


def test_fetch_detail_raises_on_http_error(monkeypatch, settings):
    monkeypatch.setattr(
        detail,
        "_one_shot_get",
        lambda url, _settings: SimpleNamespace(
            status_code=404,
            text="not found",
            headers={"content-type": "text/html"},
            url=DETAIL_URL,
        ),
    )

    with pytest.raises(DetailFetchError, match="HTTP 404 for"):
        fetch_detail(DETAIL_URL, settings)


def test_fetch_detail_rejects_private_urls(settings):
    """The detail fetch is driven by scraped URLs, so loopback targets are refused."""
    with pytest.raises(OutboundURLRejected):
        fetch_detail("http://127.0.0.1:8000/admin", settings)


def test_fetch_detail_caps_the_response_size(settings):
    """A huge page must not be buffered in memory when the web client streams it."""
    payload = b"x" * (DETAIL_MAX_BYTES + 1)
    transport = httpx2.MockTransport(
        lambda request: httpx2.Response(200, headers={"Content-Type": "text/html"}, content=payload)
    )
    with httpx2.Client(transport=transport) as client:
        with pytest.raises(DetailFetchError, match="exceeds"):
            fetch_detail("https://example.com/imovel/1", settings, client=client)


class _RecordingStream(httpx2.SyncByteStream):
    """Yield fixed chunks and record how many the reader actually consumed."""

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


def test_fetch_detail_stops_reading_at_the_cap(settings):
    """The cap must abort the read, not buffer everything and then complain."""
    stream = _RecordingStream([b"x" * DETAIL_MAX_BYTES, b"overflow", b"never-read"])
    transport = httpx2.MockTransport(
        lambda request: httpx2.Response(
            200, headers={"Content-Type": "text/html"}, stream=stream
        )
    )
    with httpx2.Client(transport=transport) as client:
        with pytest.raises(DetailFetchError, match="exceeds"):
            fetch_detail("https://example.com/imovel/1", settings, client=client)

    assert stream.consumed == 2
    assert stream.closed


def test_malformed_asset_urls_do_not_abort_extraction():
    result = extract_detail(
        '<meta property="og:image" content="https://[::1">',
        "https://example.com/imovel/1",
    )
    assert result.photos == []


def test_fetch_detail_rejects_non_html_responses(settings):
    transport = httpx2.MockTransport(
        lambda request: httpx2.Response(
            200, headers={"Content-Type": "application/pdf"}, content=b"%PDF"
        )
    )
    with httpx2.Client(transport=transport) as client:
        with pytest.raises(DetailFetchError, match="non-html"):
            fetch_detail("https://example.com/imovel/1", settings, client=client)


def test_fetch_detail_wraps_transport_errors(settings):
    def handler(_request):
        raise httpx2.ConnectError("no route")

    with httpx2.Client(transport=httpx2.MockTransport(handler)) as client:
        with pytest.raises(DetailFetchError, match="failed to fetch"):
            fetch_detail("https://example.com/imovel/1", settings, client=client)


def test_fetch_detail_resolves_photos_against_the_redirect_target(settings):
    seen = []

    def handler(request):
        seen.append(str(request.url))
        if request.url.host == "example.com":
            return httpx2.Response(302, headers={"Location": "https://example.org/listing/1"})
        return httpx2.Response(
            200,
            headers={"Content-Type": "text/html"},
            text='<meta property="og:image" content="/photo.jpg">',
        )

    with httpx2.Client(transport=httpx2.MockTransport(handler)) as client:
        result = fetch_detail("https://example.com/imovel/1", settings, client=client)

    assert "https://example.org/listing/1" in seen
    assert result.photos == ["https://example.org/photo.jpg"]


def test_fee_regex_accepts_a_colon_and_rejects_running_hours():
    colon = extract_detail("<p>Condomínio: R$ 450,00</p>", DETAIL_URL)
    hours = extract_detail("<p>Condomínio 24h</p>", DETAIL_URL)

    assert colon.condo_fee == Decimal("450")
    assert hours.condo_fee is None
    bare = extract_detail("<p>Condomínio 850 IPTU 100</p>", DETAIL_URL)
    assert (bare.condo_fee, bare.iptu) == (850, 100)


def test_svg_title_does_not_become_the_page_title():
    html = "<svg><title>WhatsApp</title></svg><title>Casa no Centro</title>"
    assert extract_detail(html, DETAIL_URL).title == "Casa no Centro"


def test_short_relative_photo_path_is_kept():
    html = '<meta property="og:image" content="/img/123.jpg">'
    assert extract_detail(html, DETAIL_URL).photos == ["https://www.chavesnamao.com.br/img/123.jpg"]


def test_one_shot_get_checks_textual_content_type_before_reading(settings, monkeypatch):
    """A non-text response is rejected before read_bounded touches the body."""
    def fail_read(*_args, **_kwargs):
        pytest.fail("body must not be read for a non-text content type")

    monkeypatch.setattr(detail, "read_bounded", fail_read)
    transport = httpx2.MockTransport(
        lambda request: httpx2.Response(
            200,
            headers={"Content-Type": "image/png"},
            content=b"\x89PNG\r\n\x1a\nxx",
        )
    )
    with pytest.raises(DetailFetchError, match="non-html"):
        detail._one_shot_get(DETAIL_URL, settings, transport=transport)


def test_detail_ordered_nodes_accepts_list_schema_type():
    """A JSON-LD @type list still marks the RealEstateListing node."""
    html = (
        '<script type="application/ld+json">'
        '{"@type": ["Product", "RealEstateListing"], '
        '"name": "Casa Lista", "description": "Boa casa"}'
        "</script>"
    )
    result = extract_detail(html, DETAIL_URL)
    assert result.title == "Casa Lista"
