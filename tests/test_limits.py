"""Column-domain limits: purpose width and non-positive price/area guards."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

from imovel.api.detail import _ppm2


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
