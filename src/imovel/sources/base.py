"""Contracts shared by every scraper type: raw listing, capabilities and the base class."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..config import Settings
from ..http import HttpClient
from ..limits import (
    STRING_LIMITS,
    clamp_area,
    clamp_count,
    clamp_money,
    truncate,
    validate_external_id,
)
from ..models import Criteria

logger = logging.getLogger(__name__)


class Capabilities(BaseModel):
    """What a scraper type can do. Drives the generic price/pagination strategy."""

    server_side_price: bool = False
    price_params: dict[str, str] = Field(default_factory=dict)
    sort_by_price_asc: bool = False
    needs_browser: bool = False
    items_per_page: int = 30
    max_pages: int | None = None


class SourceConfig(BaseModel):
    """Base for per-type configuration. Unknown keys are rejected so typos are visible."""

    model_config = ConfigDict(extra="forbid")

    host: str
    max_pages: int | None = None


class RawListing(BaseModel):
    """A listing exactly as extracted from a source, before persistence."""

    model_config = ConfigDict(extra="forbid")

    external_id: str
    url: str
    title: str = ""
    description: str | None = None
    purpose: str = "sale"
    property_type: str | None = None
    city: str | None = None
    neighborhood: str | None = None
    address: str | None = None
    price: Decimal | None = None
    condo_fee: Decimal | None = None
    iptu: Decimal | None = None
    area_usable: Decimal | None = None
    area_land: Decimal | None = None
    area_total: Decimal | None = None
    bedrooms: int | None = None
    bathrooms: int | None = None
    parking: int | None = None
    advertiser: str | None = None
    photos: list[str] = Field(default_factory=list)
    photo_large: str | None = None

    @field_validator("external_id", mode="before")
    @classmethod
    def _validate_external_id(cls, value: object) -> str | None:
        return validate_external_id(value)

    @field_validator("property_type", "purpose", "city", "neighborhood", "advertiser", mode="before")
    @classmethod
    def _truncate_columns(cls, value: object, info) -> object:
        """Keep scraped text inside the Postgres column widths."""
        return truncate(value, STRING_LIMITS[info.field_name])

    @field_validator("price", "condo_fee", "iptu", mode="after")
    @classmethod
    def _bound_money(cls, value: Decimal | None) -> Decimal | None:
        """Sites publish ``0`` for "not informed"; cap absurd fees/prices."""
        return clamp_money(value)

    @field_validator("area_usable", "area_land", "area_total", mode="after")
    @classmethod
    def _bound_area(cls, value: Decimal | None) -> Decimal | None:
        """Drop non-positive areas and keep them inside ``NUMERIC(8, 2)``."""
        return clamp_area(value)

    @field_validator("bedrooms", "bathrooms", "parking", mode="after")
    @classmethod
    def _bound_count(cls, value: int | None) -> int | None:
        """Keep malformed room/vaga counts inside the integer domain."""
        return clamp_count(value)


@dataclass(frozen=True)
class SourceSpec:
    """Detached, validated view of a `source` row."""

    id: str
    name: str
    type: str
    config: SourceConfig


class Scraper(ABC):
    type_name: str = "base"
    capabilities: Capabilities = Capabilities()
    config_model: type[SourceConfig] = SourceConfig

    def __init__(
        self,
        spec: SourceSpec,
        criteria: Criteria,
        settings: Settings,
        client: HttpClient,
    ) -> None:
        """Store the source spec, criteria, settings and HTTP client."""
        self.spec = spec
        self.criteria = criteria
        self.settings = settings
        self.client = client
        self.log = logger.getChild(spec.id)
        # Set to False by scrapers that stop before enumerating the whole source (page/item
        # caps, WAF truncation); only a complete run may deactivate unseen listings.
        self.complete = True

    @property
    def config(self) -> SourceConfig:
        return self.spec.config

    def close(self) -> None:
        """Release resources held by the scraper (browser, clients)."""
        return None

    @property
    def max_pages(self) -> int:
        """Per-source page budget, never above the global ceiling from ``criteria``."""
        configured = self.config.max_pages or self.settings.max_pages_per_source
        ceiling = self.criteria.max_pages_per_source or self.settings.max_pages_per_source
        return max(1, min(configured, ceiling))

    @property
    def min_price(self) -> Decimal:
        return Decimal(self.criteria.min_price)

    @property
    def max_price(self) -> Decimal:
        return Decimal(self.criteria.max_price)

    @property
    def requests(self) -> int:
        """Total transport requests performed by this scraper (HTTP + browser)."""
        return self.client.requests if self.client else 0

    @property
    def failed_requests(self) -> int:
        return self.client.failed if self.client else 0

    @abstractmethod
    def fetch(self) -> Iterator[RawListing]:
        """Yield raw listings. Implementations must be polite and respect ``max_pages``."""


def _hidden(node) -> bool:
    attrs = node.attributes
    if "hidden" in attrs:
        return True
    if str(attrs.get("aria-hidden", "")).lower() == "true":
        return True
    style = str(attrs.get("style", "")).replace(" ", "").lower()
    return "display:none" in style or "visibility:hidden" in style


def empty_results(tree) -> bool:
    """Require a visible, explicit empty state before treating missing cards as exhaustion."""
    for node in tree.css("[hidden], [aria-hidden='true'], [style]"):
        if _hidden(node):
            node.decompose()
    if tree.css_first('[data-qa="NO_RESULTS"], .no-results, .empty-results') is not None:
        return True
    text = " ".join(tree.body.text(separator=" ", strip=True).lower().split()) if tree.body else ""
    return text.startswith("0 imóveis encontrados") or any(message in text for message in (
        "nenhum imóvel encontrado", "nenhum resultado encontrado", "não encontramos imóveis",
        "não encontramos resultados",
    ))
