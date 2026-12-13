"""Filter parsing and R$/m² expression contracts."""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.dialects import sqlite

from imovel.models import Listing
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
    assert _decimal(raw) == Decimal(expected)


def test_filters_round_trip_does_not_multiply_by_100():
    filters = Filters(min_price=Decimal("250000.50"), max_price=Decimal("450000.75"))

    restored = Filters.from_query_string(filters.as_query())

    assert restored.min_price == Decimal("250000.50")
    assert restored.max_price == Decimal("450000.75")


def test_zero_price_filter_is_not_empty():
    assert Filters(min_price=Decimal("0")).is_empty is False
    assert Filters(max_ppm2=Decimal("0")).is_empty is False


def test_ppm2_filter_uses_real_division_and_area_total_fallback():
    sql = str(
        _apply_filters(select(Listing), Filters(max_ppm2=Decimal("5000"))).compile(
            dialect=sqlite.dialect()
        )
    )

    assert "CAST" in sql
    assert "area_total" in sql
    assert "area_usable" in sql


def test_area_parking_and_land_filters_round_trip():
    filters = Filters(bedrooms=2, parking=2, area_min=Decimal("80"), land_min=Decimal("150"))

    restored = Filters.from_query_string(filters.as_query())

    assert restored.bedrooms == 2
    assert restored.parking == 2
    assert restored.area_min == Decimal("80")
    assert restored.land_min == Decimal("150")


def test_area_and_parking_filters_reach_the_statement():
    sql = str(
        _apply_filters(
            select(Listing),
            Filters(parking=2, area_min=Decimal("80"), land_min=Decimal("150")),
        ).compile(dialect=sqlite.dialect())
    )

    assert "area_usable" in sql
    assert "area_land" in sql
    assert "parking" in sql
