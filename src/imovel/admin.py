"""Back-office views (sqladmin) used to validate collection and triage listings."""

from __future__ import annotations

import io
import time
from datetime import UTC, datetime
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from sqladmin import Admin, ModelView
from sqladmin.authentication import AuthenticationBackend
from sqladmin.filters import AllUniqueStringValuesFilter, BooleanFilter
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse

from .admin_account import verify_admin
from .auth import LoginLimiter, SharedLoginLimiter, login_keys
from .config import Settings, get_settings
from .db import session_scope
from .export import csv_from_rows, json_from_rows, rows_for_listings
from .models import AppSetting, Criteria, Listing, Run, Source, Triage
from .sessions import SessionEpoch, session_active

DEFAULT_COLUMNS = ("id",)
TEMPLATES_DIR = Path(__file__).resolve().parent / "web" / "templates"


@lru_cache(maxsize=1)
def _tz() -> ZoneInfo:
    return ZoneInfo(get_settings().tz)


def _attr_key(attr: object) -> str:
    """Return the attribute key (sqladmin passes a string; tests may pass the column)."""
    return attr.key if hasattr(attr, "key") else str(attr)


def _fmt_datetime(model: object, attr: object) -> str:
    value = getattr(model, _attr_key(attr), None)
    if not isinstance(value, datetime):
        return "-"
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(_tz()).strftime("%d/%m/%Y %H:%M")


def _fmt_brl(model: object, attr: object) -> str:
    value = getattr(model, _attr_key(attr), None)
    if value is None:
        return "-"
    return f"R$ {Decimal(value):,.0f}".replace(",", ".")


def _fmt_area(model: object, attr: object) -> str:
    value = getattr(model, _attr_key(attr), None)
    if value is None:
        return "-"
    return f"{Decimal(value):.0f} m²"


def _fmt_int(model: object, attr: object) -> str:
    value = getattr(model, _attr_key(attr), None)
    return "-" if value is None else str(value)


class AdminAuth(AuthenticationBackend):
    """Session cookie auth driven by the administrator account in the database."""

    def __init__(
        self,
        settings: Settings,
        limiter: LoginLimiter | SharedLoginLimiter,
        session_epoch: SessionEpoch,
    ) -> None:
        """Keep the settings used to validate the session cookie and the shared throttle."""
        super().__init__(
            secret_key=settings.admin_secret_key,
            session_cookie=settings.session_cookie,
            max_age=settings.session_max_age_seconds,
            same_site="lax",
            https_only=settings.session_https_only,
        )
        self.settings = settings
        self.limiter = limiter
        self.session_epoch = session_epoch

    async def login(self, request: Request) -> Response | bool:
        form = await request.form()
        username = str(form.get("username") or "")
        password = str(form.get("password") or "")
        keys = login_keys(request.client.host if request.client else None, username)
        wait = max(self.limiter.locked_for(key) for key in keys)
        if wait > 0:
            return Response(
                "Muitas tentativas de login. Tente novamente em instantes.",
                status_code=429,
                media_type="text/plain",
            )
        if verify_admin(self.settings, username, password):
            for key in keys:
                self.limiter.reset(key)
            now = time.time()
            request.session.clear()
            request.session.update(
                {
                    "authenticated": True,
                    "epoch": self.session_epoch.current(),
                    "issued_at": now,
                    "last_seen": now,
                }
            )
            return True
        for key in keys:
            self.limiter.register_failure(key)
        return False

    async def logout(self, request: Request) -> bool:
        self.session_epoch.rotate()
        request.session.clear()
        return True

    async def authenticate(self, request: Request) -> bool:
        # sqladmin has its own nested SessionMiddleware, so the outer middleware clearing a
        # revoked cookie is not enough: apply the same epoch/idle/absolute rules here.
        return session_active(
            request.session,
            self.session_epoch.current(),
            self.settings.session_idle_seconds,
            self.settings.session_max_age_seconds,
        )


class ListingAdmin(ModelView, model=Listing):
    app_settings: Settings | None = None
    name = "Listing"
    name_plural = "Listings"
    icon = "fa-solid fa-house"
    page_size = 50
    column_list = [
        Listing.id,
        Listing.source_id,
        Listing.property_type,
        Listing.neighborhood,
        Listing.price,
        Listing.area_usable,
        Listing.area_land,
        Listing.bedrooms,
        Listing.parking,
        Listing.is_active,
        Listing.group_key,
        Listing.first_seen_at,
    ]
    column_searchable_list = [
        Listing.title,
        Listing.neighborhood,
        Listing.url,
        Listing.address,
        Listing.group_key,
    ]
    column_sortable_list = [Listing.price, Listing.area_usable, Listing.bedrooms, Listing.first_seen_at]
    column_default_sort = [(Listing.first_seen_at, True)]
    column_filters = [BooleanFilter(column=Listing.is_active)]
    column_details_exclude_list = [Listing.content_hash]
    column_formatters = {
        Listing.price: _fmt_brl,
        Listing.area_usable: _fmt_area,
        Listing.area_land: _fmt_area,
        Listing.bedrooms: _fmt_int,
        Listing.parking: _fmt_int,
        Listing.first_seen_at: _fmt_datetime,
        Listing.last_seen_at: _fmt_datetime,
    }
    can_export = True

    async def export_data(self, data, export_type: str = "csv", request=None):
        """Same payload as /export.csv and /export.json: listing + triage + derived fields."""
        settings = self.app_settings or get_settings()
        with session_scope(settings) as session:
            rows = rows_for_listings(session, list(data))
        if export_type == "csv":
            body = "\ufeff" + csv_from_rows(rows)
            media, extension = "text/csv; charset=utf-8", "csv"
        else:
            body = json_from_rows(rows)
            media, extension = "application/json; charset=utf-8", "json"
        return StreamingResponse(
            io.BytesIO(body.encode("utf-8")),
            media_type=media,
            headers={
                "Content-Disposition": f'attachment; filename="imoveis.{extension}"',
                "Cache-Control": "no-store",
            },
        )

    column_export_list = [
        Listing.id,
        Listing.url,
        Listing.title,
        Listing.source_id,
        Listing.external_id,
        Listing.purpose,
        Listing.property_type,
        Listing.city,
        Listing.neighborhood,
        Listing.address,
        Listing.price,
        Listing.condo_fee,
        Listing.iptu,
        Listing.area_usable,
        Listing.area_land,
        Listing.area_total,
        Listing.bedrooms,
        Listing.bathrooms,
        Listing.parking,
        Listing.advertiser,
        Listing.photos,
        Listing.photo_large,
        Listing.group_key,
        Listing.is_active,
        Listing.first_seen_at,
        Listing.last_seen_at,
        Listing.link_checked_at,
        Listing.description,
    ]


class TriageAdmin(ModelView, model=Triage):
    name = "Triage"
    name_plural = "Triage"
    icon = "fa-solid fa-star"
    page_size = 50
    column_list = [
        Triage.listing_id,
        Triage.seen,
        Triage.interested,
        Triage.classified_at,
        Triage.notes,
        Triage.updated_at,
    ]
    column_sortable_list = [Triage.updated_at]
    column_searchable_list = [Triage.notes]
    column_filters = [
        BooleanFilter(column=Triage.seen),
        AllUniqueStringValuesFilter(column=Triage.interested),
    ]
    column_formatters = {
        Triage.updated_at: _fmt_datetime,
        Triage.classified_at: _fmt_datetime,
    }


class SourceAdmin(ModelView, model=Source):
    name = "Source"
    name_plural = "Sources"
    icon = "fa-solid fa-tower-broadcast"
    column_list = [Source.id, Source.name, Source.type, Source.enabled, Source.updated_at]
    column_searchable_list = [Source.id, Source.name, Source.type]
    column_filters = [BooleanFilter(column=Source.enabled)]


def _validate_criteria(data: dict) -> None:
    """Reject an inverted price window or non-list JSON fields from the admin form."""
    min_price = data.get("min_price")
    max_price = data.get("max_price")
    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(status_code=400, detail="min_price must be <= max_price")
    for field in ("property_types", "neighborhoods"):
        value = data.get(field)
        if value is not None and not isinstance(value, list):
            raise HTTPException(status_code=400, detail=f"{field} must be a list")


class AppSettingAdmin(ModelView, model=AppSetting):
    name = "Configuração"
    name_plural = "Configurações"
    icon = "fa-solid fa-gear"
    can_create = False
    can_delete = False
    form_columns = [AppSetting.require_login]
    column_list = [AppSetting.require_login, AppSetting.updated_at]
    column_details_list = [AppSetting.require_login, AppSetting.updated_at]
    column_labels = {
        AppSetting.require_login: "Exigir login no app",
        AppSetting.updated_at: "Atualizado em",
    }
    column_formatters = {AppSetting.updated_at: _fmt_datetime}


class CriteriaAdmin(ModelView, model=Criteria):
    name = "Criteria"
    name_plural = "Criteria"
    icon = "fa-solid fa-sliders"
    can_create = False
    can_delete = False

    async def on_model_change(self, data: dict, _model: object, _is_created: bool, _request: Request) -> None:
        """Validate the JSON/price fields before sqladmin writes the row."""
        _validate_criteria(data)


class RunAdmin(ModelView, model=Run):
    name = "Run"
    name_plural = "Runs"
    icon = "fa-solid fa-clock-rotate-left"
    can_create = False
    can_edit = False
    can_delete = False
    page_size = 50
    column_list = [
        Run.source_id,
        Run.status,
        Run.started_at,
        Run.finished_at,
        Run.fetched,
        Run.kept,
        Run.created,
        Run.updated,
        Run.skipped_out_of_range,
        Run.skipped_out_of_scope,
        Run.deactivated,
        Run.failed_requests,
    ]
    column_default_sort = [(Run.started_at, True)]
    column_filters = [AllUniqueStringValuesFilter(column=Run.status),
        AllUniqueStringValuesFilter(column=Run.source_id),]
    column_formatters = {
        Run.started_at: _fmt_datetime,
        Run.finished_at: _fmt_datetime,
        Run.min_price: _fmt_brl,
        Run.max_price: _fmt_brl,
    }


MODEL_VIEWS = (
    ListingAdmin,
    TriageAdmin,
    SourceAdmin,
    AppSettingAdmin,
    CriteriaAdmin,
    RunAdmin,
)


def build_admin(
    app,
    engine,
    settings: Settings,
    limiter: LoginLimiter | SharedLoginLimiter,
    session_epoch: SessionEpoch,
) -> Admin:
    ListingAdmin.app_settings = settings
    admin = Admin(
        app,
        engine=engine,
        authentication_backend=AdminAuth(settings, limiter, session_epoch),
        title="Imovel Scrapper",
        base_url="/admin",
        templates_dir=str(TEMPLATES_DIR),
    )
    for view in MODEL_VIEWS:
        admin.add_view(view)
    return admin
