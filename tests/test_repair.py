"""Repair of relative URLs stored before ingestion normalized them."""

from __future__ import annotations

from sqlalchemy import select

from imovel.config import Settings
from imovel.db import create_all, session_scope
from imovel.models import Listing, Source
from imovel.repair import repair_relative_urls


def _seed(tmp_path) -> Settings:
    settings = Settings(_env_file=None, database_url=f"sqlite:///{tmp_path / 'repair.db'}")
    create_all(settings)
    with session_scope(settings) as session:
        session.add(
            Source(
                id="agency",
                name="Agência",
                type="generic_html",
                config={"host": "https://agency.example"},
                enabled=True,
            )
        )
        session.add(
            Listing(
                source_id="agency",
                external_id="1",
                url="imovel/1",
                photos=["/a.jpg", "data:image/png;base64,x"],
                photo_large="/a.jpg",
                is_active=True,
            )
        )
    return settings


def test_repair_makes_urls_absolute(tmp_path):
    settings = _seed(tmp_path)

    stats = repair_relative_urls(settings)

    assert stats == {"listings": 1, "photos": 1}
    with session_scope(settings) as session:
        listing = session.scalar(select(Listing))
        assert listing.url == "https://agency.example/imovel/1"
        assert listing.photos == ["https://agency.example/a.jpg"]
        assert listing.photo_large == "https://agency.example/a.jpg"


def test_repair_dry_run_does_not_write(tmp_path):
    settings = _seed(tmp_path)

    stats = repair_relative_urls(settings, dry_run=True)

    assert stats == {"listings": 1, "photos": 1}
    with session_scope(settings) as session:
        assert session.scalar(select(Listing)).url == "imovel/1"


def test_repair_replaces_invalid_cover_with_first_photo(tmp_path):
    settings = _seed(tmp_path)
    with session_scope(settings) as session:
        listing = session.scalar(select(Listing))
        listing.photos = ["data:image/png;base64,x", "/b.jpg"]
        listing.photo_large = "javascript:void(0)"

    repair_relative_urls(settings)

    with session_scope(settings) as session:
        listing = session.scalar(select(Listing))
        assert listing.photos == ["https://agency.example/b.jpg"]
        assert listing.photo_large == "https://agency.example/b.jpg"


def test_repair_does_not_count_unchanged_photos(tmp_path):
    settings = _seed(tmp_path)
    with session_scope(settings) as session:
        listing = session.scalar(select(Listing))
        listing.photos = ["https://agency.example/a.jpg"]
        listing.photo_large = "https://agency.example/a.jpg"

    stats = repair_relative_urls(settings)

    assert stats == {"listings": 1, "photos": 0}


def test_repair_fixes_the_detail_photo_list(tmp_path):
    from imovel.models import ListingDetail

    settings = _seed(tmp_path)
    with session_scope(settings) as session:
        listing = session.scalar(select(Listing))
        session.add(
            ListingDetail(listing_id=listing.id, photos=["/detail.jpg"], description="x")
        )
        listing.url = "https://agency.example/imovel/1"
        listing.photos = ["https://agency.example/a.jpg"]
        listing.photo_large = "https://agency.example/a.jpg"

    stats = repair_relative_urls(settings)

    assert stats["photos"] == 1
    with session_scope(settings) as session:
        detail = session.scalar(select(ListingDetail))
        assert detail.photos == ["https://agency.example/detail.jpg"]


def test_repair_counts_only_rewritten_photo_urls(tmp_path):
    """Relative url alone does not count photos; one relative photo counts as one."""
    settings = _seed(tmp_path)
    with session_scope(settings) as session:
        listing = session.scalar(select(Listing))
        listing.photos = [
            "https://agency.example/a.jpg",
            "https://agency.example/b.jpg",
            "https://agency.example/c.jpg",
        ]
        listing.photo_large = listing.photos[0]
        listing.url = "imovel/1"

    stats = repair_relative_urls(settings)

    assert stats["listings"] == 1
    assert stats["photos"] == 0

    with session_scope(settings) as session:
        listing = session.scalar(select(Listing))
        listing.photos = [
            "/rel.jpg",
            "https://agency.example/b.jpg",
            "https://agency.example/c.jpg",
        ]
        listing.photo_large = listing.photos[1]

    stats = repair_relative_urls(settings)

    assert stats["listings"] == 1
    assert stats["photos"] == 1
