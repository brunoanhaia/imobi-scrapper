"""Column-domain limits: purpose width and non-positive price/area guards."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

from imovel.api.detail import _ppm2
from imovel.limits import STRING_LIMITS
from imovel.models import Listing
from imovel.sources.base import RawListing


def test_purpose_is_truncated_in_raw_and_stored_listing():
    """PURPOSE column is VARCHAR(20) and both boundaries truncate it."""
    assert STRING_LIMITS["purpose"] == 20
    raw = RawListing(external_id="1", url="https://example.com/1", purpose="v" * 40)
    assert raw.purpose == "v" * 20
    listing = Listing(
        source_id="s",
        external_id="1",
        url="https://example.com/1",
        purpose="w" * 40,
    )
    assert listing.purpose == "w" * 20


def test_price_per_sqm_rejects_non_positive_price_and_area():
    """Listing.price_per_sqm returns None for price <= 0 and area <= 0."""
    getter = Listing.price_per_sqm.fget

    def listing(price, area_usable, area_land=None, area_total=None):
        return SimpleNamespace(
            price=price,
            area_usable=area_usable,
            area_land=area_land,
            area_total=area_total,
        )

    assert getter(listing(Decimal("-1"), Decimal("10"))) is None
    assert getter(listing(Decimal("100"), Decimal("-10"))) is None
    assert getter(listing(Decimal("100"), None, Decimal("-1"))) is None
    assert getter(listing(Decimal("100"), None, None, Decimal("0"))) is None
    assert getter(listing(Decimal("100"), Decimal("10"))) == Decimal("10.00")


def test_detail_ppm2_rejects_non_positive_price_and_area():
    """Detail payload's R$/m² helper rejects price <= 0 and area <= 0."""
    def listing(price, area_usable, area_land=None, area_total=None):
        return SimpleNamespace(
            price=price,
            area_usable=area_usable,
            area_land=area_land,
            area_total=area_total,
        )

    assert _ppm2(listing(Decimal("-100"), Decimal("50"))) is None
    assert _ppm2(listing(Decimal("0"), Decimal("50"))) is None
    assert _ppm2(listing(Decimal("100"), Decimal("-50"))) is None
    assert _ppm2(listing(Decimal("100"), Decimal("0"))) is None
    assert _ppm2(listing(Decimal("100000"), Decimal("50"))) == "2000"
