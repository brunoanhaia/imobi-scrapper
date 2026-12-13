"""Probe suggestions must reference scraper types that actually exist."""

from __future__ import annotations

from types import SimpleNamespace

from imovel import probe as probe_module
from imovel.probe import FINGERPRINTS, _config_for, probe
from imovel.sources import SCRAPER_TYPES, load_all


def test_every_fingerprint_points_to_a_registered_scraper():
    load_all()
    for type_name, _markers in FINGERPRINTS:
        assert type_name in SCRAPER_TYPES


def test_probe_uses_the_final_url_for_the_config(monkeypatch):
    html = '<script type="application/ld+json">{"@type":"RealEstateListing"}</script>'

    class FakeClient:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_exc) -> None:
            pass

        def get(self, _url):
            return SimpleNamespace(
                url="https://example.org/final/page",
                text=html,
                content=html.encode(),
                status_code=200,
            )

    monkeypatch.setattr(probe_module, "HttpClient", FakeClient)

    result = probe("https://example.com/old", SimpleNamespace())

    assert result.url == "https://example.org/final/page"
    assert result.suggested_type == "json_ld"
    assert result.suggested_config["host"] == "https://example.org"


def test_olx_config_uses_the_single_sale_path():
    config = _config_for(
        "olx_html",
        "https://www.olx.com.br/imoveis/venda/estado-sp/rio-claro",
        "",
        "https://www.olx.com.br",
        "Rio Claro",
    )
    assert config["sale_path"] == "imoveis/venda/estado-sp/rio-claro"
