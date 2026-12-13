"""``imoview_api`` scraper type: agencies hosted by Imoview."""
# Imoview-backed sites render the search page with JavaScript and fetch results from
# ``POST /retornar-imoveis-disponiveis`` with a large form payload. The backend replies with
# ``{"quantidade": N, "lista": [...]}`` and accepts a server-side price window
# (``valorde``/``valorate``), which avoids crawling the whole catalog.

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from typing import Any, cast
from urllib.parse import quote

from ..normalize import (
    clean_text,
    guess_property_type,
    parse_area,
    parse_decimal,
    parse_int,
    same_city,
)
from . import register
from .base import Capabilities, RawListing, Scraper, SourceConfig

PAGE_SIZE = 20


def _base_form() -> dict[str, str | int]:
    """Mirror of the payload the site itself posts; omitting fields makes the backend 500."""
    return {
        "finalidade": "venda",
        "codigounidade": "",
        "codigocondominio": 0,
        "codigoproprietario": 0,
        "codigocaptador": 0,
        "codigosimovei": 0,
        "codigocidade": 0,
        "codigoregiao": 0,
        "bairros[0][cidade]": "",
        "bairros[0][codigo]": "",
        "bairros[0][estado]": "",
        "bairros[0][estadoUrl]": "",
        "bairros[0][nome]": "Todos",
        "bairros[0][nomeUrl]": "todos-os-bairros",
        "bairros[0][regiao]": "",
        "endereco": "",
        "edificio": "",
        "numeroquartos": 0,
        "numerovagas": 0,
        "numerobanhos": 0,
        "numerosuite": 0,
        "numerovaranda": 0,
        "numeroelevador": 0,
        "valorde": 0,
        "valorate": 0,
        "areade": 0,
        "areaate": 0,
        "areaexternade": 0,
        "areaexternaate": 0,
        "destaque": 0,
        "opcaoimovel[codigo]": 0,
        "opcaoimovel[nome]": "",
        "opcaoimovel[nomeUrl]": "todas-as-opcoes",
        "codigoOpcaoimovel": 0,
        "numeropagina": 1,
        "numeroregistros": PAGE_SIZE,
        "ordenacao": "dataatualizacaodesc",
        "condominio[codigo]": 0,
        "condominio[nome]": "",
        "condominio[nomeUrl]": "todos-os-condominios",
        "retornomapaapp": "false",
        "codigoempreendimentomae": "",
    }


class ImoviewConfig(SourceConfig):
    city: str = "Rio Claro"
    city_code: int = 0
    ordering: str = "dataatualizacaodesc"


@register("imoview_api")
class ImoviewScraper(Scraper):
    capabilities = Capabilities(
        server_side_price=True,
        price_params={"min": "valorde", "max": "valorate"},
        items_per_page=PAGE_SIZE,
    )
    config_model = ImoviewConfig

    @property
    def imoview_config(self) -> ImoviewConfig:
        return cast(ImoviewConfig, self.spec.config)

    @property
    def endpoint(self) -> str:
        return f"{self.config.host.rstrip('/')}/retornar-imoveis-disponiveis"

    def _form(self, page: int) -> dict[str, str | int]:
        form = _base_form()
        form.update(
            {
                "valorde": int(self.min_price),
                "valorate": int(self.max_price),
                "numeropagina": page,
                "numeroregistros": PAGE_SIZE,
                "ordenacao": self.imoview_config.ordering,
                "codigocidade": self.imoview_config.city_code,
            }
        )
        return form

    def fetch(self) -> Iterator[RawListing]:
        total: int | None = None
        for page in range(1, self.max_pages + 1):
            payload = self._fetch_page(page)
            if payload is None:
                self.complete = False
                return

            items = payload.get("lista") or []
            if not isinstance(items, list):
                self.log.warning("unexpected lista shape on page %s", page)
                self.complete = False
                return
            total = self._update_total(payload, total)
            if not items:
                if total and page * PAGE_SIZE >= total:
                    return
                self.complete = False
                return

            yield from self._parse_all(items)

            if len(items) < PAGE_SIZE:
                return
            if total and page * PAGE_SIZE >= total:
                return
        self.complete = False

    def _update_total(self, payload: dict[str, Any], total: int | None) -> int | None:
        if total is not None:
            return total
        count = parse_int(payload.get("quantidade")) or 0
        self.log.info("source reports %s listings for the price window", count)
        return count

    def _parse_all(self, items: list[dict[str, Any]]) -> Iterator[RawListing]:
        for item in items:
            if not isinstance(item, dict):
                continue
            raw = self._parse_item(item)
            if raw is not None:
                yield raw

    def _fetch_page(self, page: int) -> dict[str, Any] | None:
        response = self.client.post(
            self.endpoint,
            data=self._form(page),
            headers={
                "X-Requested-With": "XMLHttpRequest",
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "Referer": f"{self.config.host.rstrip('/')}/",
                "Origin": self.config.host.rstrip("/"),
            },
        )
        try:
            payload = response.json()
        except ValueError:
            self.log.warning("non-JSON response from %s (page %s)", self.endpoint, page)
            return None
        if not isinstance(payload, dict):
            self.log.warning("unexpected JSON shape from %s (page %s)", self.endpoint, page)
            return None
        return payload

    def _identity(self, item: dict[str, Any]) -> tuple[str, str, str] | None:
        """City check plus the (code, slug) pair the public URL is built from."""
        city = clean_text(item.get("cidade") or "")
        if not same_city(city, self.imoview_config.city):
            self.log.debug("skipping other city: %s", city)
            return None

        code = item.get("codigoauxiliar") or item.get("codigo")
        slug = clean_text(item.get("url_amigavel") or "").strip("/")
        if not code or not slug:
            return None
        return str(code), slug, city

    @staticmethod
    def _photos(item: dict[str, Any]) -> list[str]:
        photos = [
            str(photo.get("urlp"))
            for photo in (item.get("fotos") or [])
            if isinstance(photo, dict) and photo.get("urlp")
        ]
        if not photos and item.get("urlfotoprincipalp"):
            photos = [str(item["urlfotoprincipalp"])]
        return photos

    @staticmethod
    def _money(item: dict[str, Any]) -> tuple[Decimal | None, Decimal | None]:
        price = parse_decimal(item.get("valor"))
        condo_fee = parse_decimal(item.get("valorcondominio"))
        price = Decimal(price) if price and price > 0 else None
        condo_fee = Decimal(condo_fee) if condo_fee and condo_fee > 0 else None
        return price, condo_fee

    def _parse_item(self, item: dict[str, Any]) -> RawListing | None:
        identity = self._identity(item)
        if identity is None:
            return None
        code, slug, city = identity

        price, condo_fee = self._money(item)
        kind = clean_text(item.get("tipo") or "")
        neighborhood = clean_text(item.get("bairro") or "")

        return RawListing(
            external_id=code,
            url=f"{self.config.host.rstrip('/')}/imovel/{quote(slug)}/{quote(str(code))}",
            title=self._title(item, kind, neighborhood),
            description=clean_text(item.get("titulo") or "") or None,
            property_type=guess_property_type(kind, item.get("titulo")),
            city=city or self.imoview_config.city,
            neighborhood=neighborhood or None,
            address=clean_text(item.get("endereco") or "") or None,
            price=price,
            area_usable=self._usable_area(item),
            area_land=parse_area(item.get("arealote")),
            condo_fee=condo_fee,
            bedrooms=parse_int(item.get("numeroquartos")),
            bathrooms=parse_int(item.get("numerobanhos")),
            parking=parse_int(item.get("numerovagas")),
            photos=self._photos(item),
        )

    @staticmethod
    def _title(item: dict[str, Any], kind: str, neighborhood: str) -> str:
        composed = clean_text(f"{kind} - {neighborhood}".strip(" -"))
        return composed or clean_text(item.get("titulo") or "")

    @staticmethod
    def _usable_area(item: dict[str, Any]) -> Decimal | None:
        return parse_area(item.get("areaprincipal")) or parse_area(item.get("areainterna"))


__all__ = ["ImoviewConfig", "ImoviewScraper"]
