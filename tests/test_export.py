"""Export tests: chunked iteration and batched source counts."""

from __future__ import annotations

from decimal import Decimal

from imovel.config import Settings
from imovel.db import create_all, session_scope
from imovel.export import iter_rows, to_csv
from imovel.models import Listing, Source
from imovel.querying import Filters


def _settings(tmp_path) -> Settings:
    return Settings(_env_file=None, database_url=f"sqlite:///{tmp_path / 'export.db'}")


def _seed(settings: Settings) -> None:
    create_all(settings)
    with session_scope(settings) as session:
        session.add_all(
            [
                Source(id="a", name="A", type="json_ld", config={}, enabled=True),
                Source(id="b", name="B", type="json_ld", config={}, enabled=True),
            ]
        )
        session.add_all(
            [
                Listing(
                    source_id="a",
                    external_id="1",
                    url="https://x/1",
                    title="1",
                    group_key="g",
                    price=Decimal("100"),
                    is_active=True,
                ),
                Listing(
                    source_id="b",
                    external_id="2",
                    url="https://x/2",
                    title="2",
                    group_key="g",
                    price=Decimal("200"),
                    is_active=True,
                ),
                Listing(
                    source_id="a",
                    external_id="3",
                    url="https://x/3",
                    title="3",
                    group_key=None,
                    price=Decimal("300"),
                    is_active=True,
                ),
            ]
        )


def test_iter_rows_walks_chunks_and_counts_sources(tmp_path):
    """Rows are read in id chunks and source counts are batched per chunk."""
    settings = _settings(tmp_path)
    _seed(settings)

    with session_scope(settings) as session:
        rows = list(iter_rows(session, Filters(), chunk_size=2))

    assert [row["external_id"] for row in rows] == ["1", "2", "3"]
    counts = {row["external_id"]: row["sources_count"] for row in rows}
    assert counts == {"1": 2, "2": 2, "3": 1}


def test_to_csv_streams_the_same_rows(tmp_path):
    """The streamed CSV keeps the header plus every row."""
    settings = _settings(tmp_path)
    _seed(settings)

    with session_scope(settings) as session:
        body = to_csv(session, Filters())

    assert len(body.splitlines()) == 4  # header + three rows
    assert "https://x/1" in body
    assert "https://x/3" in body


def test_csv_neutralizes_spreadsheet_formulas():
    """Scraped text must never start a cell with a formula marker."""
    from imovel.export import csv_from_rows

    body = csv_from_rows(
        [
            {
                "title": '=HYPERLINK("http://evil.example","clique")',
                "description": "+cmd|' /C calc'!A0",
                "address": "@SUM(A1:A2)",
                "url": "-2+3",
            }
        ]
    )

    assert "'=HYPERLINK" in body
    assert "'+cmd" in body
    assert "'@SUM" in body
    assert "'-2+3" in body


def test_json_export_keeps_photos_as_an_array_and_merges_detail(tmp_path):
    import json

    from imovel.export import json_from_rows
    from imovel.models import ListingDetail

    settings = _settings(tmp_path)
    _seed(settings)
    with session_scope(settings) as session:
        listing = session.query(Listing).filter_by(external_id="1").one()
        listing.photos = []
        session.add(
            ListingDetail(
                listing_id=listing.id,
                description="Descrição enriquecida",
                photos=["https://x/detail.jpg"],
                condo_fee=Decimal("450"),
                iptu=Decimal("120"),
                area_land=Decimal("250"),
            )
        )
        rows = list(iter_rows(session, Filters()))

    payload = json.loads(json_from_rows(rows))
    first = next(row for row in payload if row["external_id"] == "1")
    assert first["photos"] == ["https://x/detail.jpg"]
    assert first["description"] == "Descrição enriquecida"
    assert first["condo_fee"] == 450.0
    assert first["iptu"] == 120.0
    assert first["area_land"] == 250.0
    import csv
    import io

    from imovel.export import to_csv

    with session_scope(settings) as session:
        csv_body = to_csv(session, Filters())
    reader = csv.DictReader(io.StringIO(csv_body), delimiter=";")
    csv_row = next(row for row in reader if row["url"] == "https://x/1")
    assert csv_row["condo_fee"] == "450"
    assert csv_row["iptu"] == "120"
    assert csv_row["area_land"] == "250"
