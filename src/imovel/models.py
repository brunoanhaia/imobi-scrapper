"""SQLAlchemy models: sources, listings, price history, user triage, runs and criteria."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, validates

from .limits import (
    STRING_LIMITS,
    clamp_area,
    clamp_count,
    clamp_money,
    clamp_price,
    truncate,
    validate_external_id,
)

CASCADE_ALL = "all, delete-orphan"
LISTING_ID = "listing.id"


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Purpose(StrEnum):
    sale = "sale"


class Interested(StrEnum):
    yes = "yes"
    no = "no"
    maybe = "maybe"


class RunStatus(StrEnum):
    ok = "ok"
    partial = "partial"
    failed = "failed"
    suspect = "suspect"


class Source(Base):
    """One scraped site. ``type`` selects the scraper class; ``config`` is validated by it."""

    __tablename__ = "source"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(40))
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    listings: Mapped[list[Listing]] = relationship(back_populates="source")

    @validates("id")
    def _bound_id(self, _key: str, value: object) -> str:
        """Reject a source id that would not fit the primary-key column."""
        text = str(value)
        if len(text) > STRING_LIMITS["source_id"]:
            raise ValueError("source id must be at most 64 characters")
        return text

    @validates("name", "type")
    def _truncate_columns(self, key: str, value: object) -> object:
        """Keep admin edits inside the Postgres ``VARCHAR`` widths."""
        return truncate(value, STRING_LIMITS[f"source_{key}"])

    def __repr__(self) -> str:
        """Return a debug representation."""
        return f"<Source {self.id} type={self.type} enabled={self.enabled}>"


class Listing(Base):
    """Normalized listing. Unique per (source, external_id) so re-runs are idempotent."""

    __tablename__ = "listing"
    __table_args__ = (
        UniqueConstraint("source_id", "external_id", name="uq_listing_source_external"),
        Index("ix_listing_price", "price"),
        Index("ix_listing_neighborhood", "neighborhood"),
        Index("ix_listing_active_first_seen", "is_active", "first_seen_at"),
        Index("ix_listing_active_neighborhood", "is_active", "neighborhood"),
        Index("ix_listing_active_price", "is_active", "price"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[str] = mapped_column(
        ForeignKey("source.id", ondelete="CASCADE")
    )
    external_id: Mapped[str] = mapped_column(String(120))
    url: Mapped[str] = mapped_column(Text)

    title: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    purpose: Mapped[str] = mapped_column(String(20), default=Purpose.sale.value)
    property_type: Mapped[str | None] = mapped_column(String(30))

    city: Mapped[str | None] = mapped_column(String(120), default="Rio Claro")
    neighborhood: Mapped[str | None] = mapped_column(String(120))
    address: Mapped[str | None] = mapped_column(Text)

    price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    condo_fee: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    iptu: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    area_usable: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    area_land: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    area_total: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    bedrooms: Mapped[int | None] = mapped_column(Integer)
    bathrooms: Mapped[int | None] = mapped_column(Integer)
    parking: Mapped[int | None] = mapped_column(Integer)

    advertiser: Mapped[str | None] = mapped_column(String(200))
    photos: Mapped[list] = mapped_column(JSON, default=list)
    photo_large: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str | None] = mapped_column(String(40))
    group_key: Mapped[str | None] = mapped_column(String(16), index=True)
    # Manual dedupe correction. ``None`` means "use the heuristic group_key".
    group_key_override: Mapped[str | None] = mapped_column(String(64), index=True)
    group_key_override_reason: Mapped[str | None] = mapped_column(String(200))

    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    link_attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    link_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # ``http_gone`` keeps a 404/410 listing inactive when the catalog API still returns it.
    deactivated_reason: Mapped[str | None] = mapped_column(String(32))

    source: Mapped[Source] = relationship(back_populates="listings")
    triage: Mapped[Triage | None] = relationship(
        back_populates="listing", uselist=False, cascade=CASCADE_ALL, lazy="selectin"
    )
    detail: Mapped[ListingDetail | None] = relationship(
        back_populates="listing", uselist=False, cascade=CASCADE_ALL
    )
    price_history: Mapped[list[PriceHistory]] = relationship(
        back_populates="listing", cascade=CASCADE_ALL
    )

    @validates("external_id")
    def _validate_external_id(self, _key: str, value: object) -> str | None:
        return validate_external_id(value)

    @validates("property_type", "purpose", "city", "neighborhood", "advertiser")
    def _truncate_columns(self, key: str, value: object) -> object:
        """Keep every writer (scraper, admin, import) inside the Postgres column widths."""
        return truncate(value, STRING_LIMITS[key])

    @validates("price", "condo_fee", "iptu")
    def _bound_money(self, _key: str, value: object) -> Decimal | None:
        """Reject non-positive values and cap them at ``NUMERIC(12, 2)``."""
        return clamp_money(value)

    @validates("area_usable", "area_land", "area_total")
    def _bound_area(self, _key: str, value: object) -> Decimal | None:
        """Reject non-positive areas and cap them at ``NUMERIC(8, 2)``."""
        return clamp_area(value)

    @validates("bedrooms", "bathrooms", "parking")
    def _bound_count(self, _key: str, value: object) -> int | None:
        """Keep malformed room/vaga counts inside the integer domain."""
        return clamp_count(value)

    @property
    def price_per_sqm(self) -> Decimal | None:
        area = self.area_usable or self.area_land or self.area_total
        if not self.price or self.price <= 0 or not area or area <= 0:
            return None
        return (Decimal(self.price) / Decimal(area)).quantize(Decimal("0.01"))

    @property
    def photo_count(self) -> int:
        return len(self.photos or [])

    def __repr__(self) -> str:
        """Return a debug representation."""
        return f"<Listing {self.id} {self.neighborhood} {self.price}>"


class PriceHistory(Base):
    __tablename__ = "price_history"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    listing_id: Mapped[int] = mapped_column(
        ForeignKey(LISTING_ID, ondelete="CASCADE"), index=True
    )
    price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    listing: Mapped[Listing] = relationship(back_populates="price_history")


class Triage(Base):
    """User-owned flags. The scraper never writes to this table."""

    __tablename__ = "triage"

    listing_id: Mapped[int] = mapped_column(
        ForeignKey(LISTING_ID, ondelete="CASCADE"), primary_key=True
    )
    seen: Mapped[bool] = mapped_column(Boolean, default=False)
    interested: Mapped[str | None] = mapped_column(String(10))
    classified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    listing: Mapped[Listing] = relationship(back_populates="triage")


class Run(Base):
    """Audit row per (source, execution)."""

    __tablename__ = "run"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[str] = mapped_column(String(64), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    status: Mapped[str] = mapped_column(String(20), default=RunStatus.ok.value)
    fetched: Mapped[int] = mapped_column(Integer, default=0)
    kept: Mapped[int] = mapped_column(Integer, default=0)
    created: Mapped[int] = mapped_column(Integer, default=0)
    updated: Mapped[int] = mapped_column(Integer, default=0)
    deactivated: Mapped[int] = mapped_column(Integer, default=0)
    skipped_out_of_range: Mapped[int] = mapped_column(Integer, default=0)
    skipped_out_of_scope: Mapped[int] = mapped_column(Integer, default=0)
    skipped_other_city: Mapped[int] = mapped_column(Integer, default=0)
    skipped_invalid: Mapped[int] = mapped_column(Integer, default=0)
    requests: Mapped[int] = mapped_column(Integer, default=0)
    failed_requests: Mapped[int] = mapped_column(Integer, default=0)

    min_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    max_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    error: Mapped[str | None] = mapped_column(Text)

    def __repr__(self) -> str:
        """Return a debug representation."""
        return f"<Run {self.source_id} {self.status} kept={self.kept}>"


class Criteria(Base):
    """Editable search criteria (singleton row with id=1)."""

    __tablename__ = "criteria"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    purpose: Mapped[str] = mapped_column(String(20), default=Purpose.sale.value)
    min_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("100000"))
    max_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("600000"))
    property_types: Mapped[list] = mapped_column(JSON, default=list)
    neighborhoods: Mapped[list] = mapped_column(JSON, default=list)
    max_pages_per_source: Mapped[int] = mapped_column(Integer, default=15)
    max_items_per_run: Mapped[int] = mapped_column(Integer, default=1500)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    @validates("min_price", "max_price")
    def _bound_price(self, _key: str, value: object) -> Decimal:
        """Keep admin/CLI overrides inside ``NUMERIC(12, 2)``; zero is a valid minimum."""
        return clamp_price(value)

    def __repr__(self) -> str:
        """Return a debug representation."""
        return f"<Criteria {self.min_price}-{self.max_price}>"


class ListingDetail(Base):
    """On-demand detail fetched from the listing page (photos, description, fees)."""

    __tablename__ = "listing_detail"

    listing_id: Mapped[int] = mapped_column(
        ForeignKey(LISTING_ID, ondelete="CASCADE"), primary_key=True
    )
    title: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    photos: Mapped[list] = mapped_column(JSON, default=list)
    condo_fee: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    iptu: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    area_land: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    error: Mapped[str | None] = mapped_column(Text)

    @validates("condo_fee", "iptu")
    def _bound_money(self, _key: str, value: object) -> Decimal | None:
        """Keep detail-page fees inside ``NUMERIC(12, 2)``."""
        return clamp_money(value)

    @validates("area_land")
    def _bound_area(self, _key: str, value: object) -> Decimal | None:
        """Keep detail-page land areas inside ``NUMERIC(8, 2)``."""
        return clamp_area(value)

    listing: Mapped[Listing] = relationship(back_populates="detail")


class AdminAccount(Base):
    """The single administrator login created by the first-run setup screen."""

    __tablename__ = "admin_account"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class AppSetting(Base):
    """Singleton application preferences editable in the admin back office."""

    __tablename__ = "app_setting"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    require_login: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class TriageEvent(Base):
    """Append-only log of triage decisions, powering undo and simple statistics."""

    __tablename__ = "triage_event"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    listing_id: Mapped[int] = mapped_column(
        ForeignKey(LISTING_ID, ondelete="CASCADE"), index=True
    )
    decision: Mapped[str] = mapped_column(String(10))
    # Groups the events written by one bulk action so the whole batch can be undone.
    batch_id: Mapped[str | None] = mapped_column(String(32), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )


class SavedFilter(Base):
    """A named filter string the user can reapply from the triage UI."""

    __tablename__ = "saved_filter"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120))
    query: Mapped[str] = mapped_column(Text, default="")
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    def __repr__(self) -> str:
        """Return a debug representation."""
        return f"<SavedFilter {self.id} {self.name!r}>"


class DigestRun(Base):
    """Audit row for one digest build/send, used for idempotency."""

    __tablename__ = "digest_run"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    # Coverage cutoff for the next digest; older rows stored delivery time.
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    channel: Mapped[str] = mapped_column(String(20), default="telegram")
    status: Mapped[str] = mapped_column(String(20), default="pending")
    payload_hash: Mapped[str | None] = mapped_column(String(64))
    error: Mapped[str | None] = mapped_column(Text)


class NotificationSettings(Base):
    """Singleton row with the Telegram bot configuration (token encrypted at rest)."""

    __tablename__ = "notification_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    telegram_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    telegram_chat_id: Mapped[str | None] = mapped_column(String(64))
    telegram_token_ciphertext: Mapped[str | None] = mapped_column(Text)
    telegram_token_hint: Mapped[str | None] = mapped_column(String(8))
    digest_hour: Mapped[int | None] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_test_ok: Mapped[bool | None] = mapped_column(Boolean)
    last_test_error: Mapped[str | None] = mapped_column(String(200))
