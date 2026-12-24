"""Filter parsing and R$/m² expression contracts."""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select

from imovel.models import Listing, Source
from imovel.querying import Filters, _apply_filters, _decimal


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("250000.50", "250000.50"),
        ("250000,50", "250000.50"),
        ("1.250.000", "1250000"),
        ("1,250,000", "1250000"),
        ("250.000", "250000"),
        ("4500.75", "4500.75"),
        ("0,500", "0.500"),
    ],
)
def test_decimal_accepts_iso_and_brazilian_amounts(raw, expected):
    """Decimal accepts iso and brazilian amounts."""
    assert _decimal(raw) == Decimal(expected)


def test_filters_round_trip_does_not_multiply_by_100():
    """Filters round trip does not multiply by 100."""
    filters = Filters(min_price=Decimal("250000.50"), max_price=Decimal("450000.75"))

    restored = Filters.from_query_string(filters.as_query())

    assert restored.min_price == Decimal("250000.50")
    assert restored.max_price == Decimal("450000.75")


def test_zero_price_filter_is_not_empty():
    """Zero price filter is not empty."""
    assert Filters(min_price=Decimal("0")).is_empty is False
    assert Filters(max_ppm2=Decimal("0")).is_empty is False


@pytest.mark.parametrize(("filters", "expected"), [
    (Filters(max_ppm2=Decimal("5000")), ["fallback", "large"]),
    (Filters(area_min=Decimal("90")), ["fallback", "large"]),
    (Filters(land_min=Decimal("150")), ["small", "large"]),
    (Filters(parking=2), ["large"]),
    (Filters(parking=0), ["fallback", "small", "large"]),
])
def test_numeric_predicates(session, filters, expected):
    """Numeric predicates."""
    session.add(Source(id="s", name="S", type="json_ld", config={}))
    for name, usable, total, land, parking in [
        ("fallback", None, 100, None, None), ("small", 80, 120, 150, 1), ("large", 110, 110, 180, 2),
    ]:
        session.add(Listing(source_id="s", external_id=name, url=f"https://example.com/{name}",
                            price=500000, area_usable=usable, area_total=total,
                            area_land=land, parking=parking))
    session.flush()
    statement = _apply_filters(select(Listing.external_id), filters).order_by(Listing.id)
    assert list(session.scalars(statement)) == expected


def test_area_parking_and_land_filters_round_trip():
    """Area parking and land filters round trip."""
    filters = Filters(bedrooms=2, parking=2, area_min=Decimal("80"), land_min=Decimal("150"))

    restored = Filters.from_query_string(filters.as_query())

    assert restored.bedrooms == 2
    assert restored.parking == 2
    assert restored.area_min == Decimal("80")
    assert restored.land_min == Decimal("150")


def test_ambiguous_amount_round_trip():
    """Ambiguous amount round trip."""
    filters = Filters.from_query_string("preco_min=000900.000&preco_max=900.000")
    assert (filters.min_price, filters.max_price) == (900, 900000)
    assert Filters.from_query_string(filters.as_query()) == filters


def test_price_metrics_and_report_use_area_total_fallback():
    """Card metrics and duplicate descriptions fall back to area_total."""
    from types import SimpleNamespace

    from imovel.report import DuplicateGroup
    from imovel.web.queries import _price_metrics

    listing = SimpleNamespace(
        price=Decimal("350000"),
        area_usable=None,
        area_land=None,
        area_total=Decimal("70"),
        source_id="s",
        neighborhood="Centro",
        property_type="house",
    )
    price, ppm2 = _price_metrics(listing)
    assert price == Decimal("350000")
    assert ppm2 == Decimal("5000")
    assert "70 m²" in DuplicateGroup(group_key="g", listings=[listing]).describe()


def test_price_metrics_rejects_non_positive_price_and_area():
    """Card metrics return no R$/m² when a restored row has price/area <= 0."""
    from types import SimpleNamespace

    from imovel.web.queries import _price_metrics

    def listing(price: Decimal, area: Decimal):
        return SimpleNamespace(price=price, area_usable=area, area_land=None, area_total=None)

    assert _price_metrics(listing(Decimal("-100"), Decimal("70"))) == (Decimal("-100"), None)
    assert _price_metrics(listing(Decimal("0"), Decimal("70"))) == (Decimal("0"), None)
    assert _price_metrics(listing(Decimal("350000"), Decimal("0"))) == (Decimal("350000"), None)
    assert _price_metrics(listing(Decimal("350000"), Decimal("-70"))) == (Decimal("350000"), None)


def test_filters_payload_keeps_decimal_text_unescaped_for_forms():
    """Filter payload decimals are raw decimal text; query strings apply URL escaping."""
    from urllib.parse import urlencode

    from imovel.api.listings import _filters_payload

    filters = Filters(
        min_price=Decimal("1e6"),
        max_price=Decimal("250000.50"),
        area_min=Decimal("120.500"),
    )
    payload = _filters_payload(filters)
    assert payload["min_price"] == "1E+6"
    assert payload["max_price"] == "250000.50"
    assert payload["area_min"] == "120.5000"
    query = urlencode(
        {
            "preco_min": payload["min_price"],
            "preco_max": payload["max_price"],
            "area_min": payload["area_min"],
        }
    )
    assert "1E%2B6" in query
    restored = Filters.from_query_string(query)
    assert restored.min_price == filters.min_price
    assert restored.max_price == filters.max_price
    assert restored.area_min == filters.area_min


def test_sql_ppm2_skips_zero_areas_and_non_positive_prices(session):
    """SQL area/ppm2 metrics mirror Python: skip zero areas and invalid prices."""
    from sqlalchemy import text

    from imovel.querying import _ppm2_expression

    session.add(Source(id="s2", name="S2", type="json_ld", config={}))
    good = Listing(
        source_id="s2",
        external_id="good",
        url="https://example.com/good",
        price=Decimal("350000"),
        area_total=Decimal("70"),
        is_active=True,
    )
    bad = Listing(
        source_id="s2",
        external_id="bad",
        url="https://example.com/bad",
        price=Decimal("100"),
        area_usable=Decimal("70"),
        is_active=True,
    )
    session.add_all([good, bad])
    session.flush()
    session.execute(
        text(
            "UPDATE listing SET area_usable=0, area_land=NULL, area_total=70, price=350000 "
            "WHERE id=:id"
        ),
        {"id": good.id},
    )
    session.execute(
        text(
            "UPDATE listing SET area_usable=70, area_land=NULL, area_total=NULL, price=-100 "
            "WHERE id=:id"
        ),
        {"id": bad.id},
    )
    rows = dict(
        session.execute(
            select(Listing.external_id, _ppm2_expression()).where(
                Listing.id.in_([good.id, bad.id])
            )
        ).all()
    )
    assert rows["good"] == pytest.approx(5000.0)
    assert rows["bad"] is None
    ordered = session.scalars(
        select(Listing)
        .where(Listing.id.in_([good.id, bad.id]))
        .order_by(_ppm2_expression().asc().nulls_last())
    ).all()
    assert [item.external_id for item in ordered] == ["good", "bad"]
    filtered = session.scalars(
        _apply_filters(
            select(Listing).where(Listing.id.in_([good.id, bad.id])),
            Filters(max_ppm2=Decimal("6000")),
        )
    ).all()
    assert [item.external_id for item in filtered] == ["good"]


def test_area_min_uses_usable_or_total_not_land(session):
    """The useful-area minimum ignores area_land when usable/total are set."""
    session.add(Source(id="s3", name="S3", type="json_ld", config={}))
    session.add(
        Listing(
            source_id="s3",
            external_id="landonly",
            url="https://example.com/landonly",
            price=Decimal("500000"),
            area_usable=None,
            area_land=Decimal("300"),
            area_total=Decimal("60"),
            is_active=True,
        )
    )
    session.flush()
    query = _apply_filters(select(Listing.external_id), Filters(area_min=Decimal("80")))
    assert list(session.scalars(query)) == []
    low = _apply_filters(select(Listing.external_id), Filters(area_min=Decimal("50")))
    assert list(session.scalars(low)) == ["landonly"]
