"""Server-rendered triage interface (HTMX + Jinja2), mobile first."""
# Mounted on the same FastAPI app as the ``sqladmin`` back office. Authentication reuses the
# admin credentials and the ``session`` cookie, so one login covers both.

from __future__ import annotations

import hashlib
import logging
import re
import secrets as stdlib_secrets
import time
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

import httpx2
from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..admin_account import SetupState, create_admin, initialize_setup, verify_admin
from ..auth import LoginLimiter, login_keys
from ..backup import BackupManager
from ..config import Settings
from ..db import session_scope, streaming_session
from ..detail import DetailFetchError, fetch_detail
from ..export import SCOPES, iter_csv, iter_json
from ..health import banner_message, source_health
from ..imaging import ImageError, ImageProxy, ImageURLRejected
from ..insights import for_listing as insights_for_listing
from ..links import PLAIN_HTTP_TYPES, apply_probe, link_is_fresh, probe_status
from ..market import for_listing as market_for_listing
from ..models import Listing, ListingDetail, PriceHistory, Triage, TriageEvent, utcnow
from ..netguard import PinnedTransport, guarded_event_hooks
from ..passwords import MIN_PASSWORD_LENGTH
from ..querying import _apply_filters, _unseen, effective_group_key
from ..secrets import SETUP_TOKEN_FILENAME, remove_secret
from ..sessions import EPOCH_FILENAME, SessionEpoch
from .backup_routes import router as backup_router
from .common import (
    BASE_DIR,
    csrf_token,
    ensure_auth,
    require_csrf,
    settings_of,
    templates,
    verify_csrf,
)
from .groups import merge_targets
from .groups import router as groups_router
from .notes import router as notes_router
from .queries import Filters, card_payload, fetch_cards, fetch_deck, filter_options
from .saved_filters import default_query, list_saved
from .saved_filters import router as saved_filters_router
from .security import (
    ADMIN_BODY_LIMIT,
    UNSAFE_METHODS,
    WEB_BODY_LIMIT,
    RequestGuardMiddleware,
    SessionIdleMiddleware,
    SetupGuardMiddleware,
)
from .status import router as status_router
from .telegram_settings import router as telegram_router

logger = logging.getLogger(__name__)

DETAIL_TTL = timedelta(days=7)
DETAIL_RETRY = timedelta(minutes=10)  # after a failure, retry soon instead of waiting a week
DECISIONS = {"yes", "no", "maybe", "seen"}
BULK_DECISIONS = {"yes", "no", "maybe"}
BULK_ACTIONS = {"yes": "Aprovar", "no": "Remover", "maybe": "Marcar como talvez"}
INVALID_DECISION = "decisão inválida"
LISTING_NOT_FOUND = "imóvel não encontrado"
HOME_PATH = "/novos"
LOGIN_PATH = "/login"
MAX_BULK = 5000
SETUP_TEMPLATE = "setup.html"
SETUP_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,64}$")
MAX_PAGE = 10000
BULK_TOO_MANY = "muitos imóveis ({limit}+); refine os filtros antes de aplicar em lote"
LOGIN_TEMPLATE = "login.html"
PLACEHOLDER_SVG = (BASE_DIR / "static" / "placeholder.svg").read_bytes()



def _safe_next(value: str) -> str:
    """Only allow plain relative in-app paths (no open redirect, no header tricks)."""
    if not value or not value.startswith("/") or value.startswith("//"):
        return ""
    # Backslashes are normalized to slashes by some browsers, and control characters never
    # belong in a redirect target.
    if "\\" in value or any(ord(char) < 0x20 for char in value):
        return ""
    parts = urlsplit(value)
    if parts.scheme or parts.netloc:
        return ""
    return value


def _with_params(url: str, **params: object) -> str:
    separator = "&" if "?" in url else "?"
    return f"{url}{separator}{urlencode({k: str(v) for k, v in params.items()})}"


def _bulk_statement(filters: Filters):
    """Active, unseen listings matching the current filters."""
    return _apply_filters(
        select(Listing)
        .outerjoin(Triage, Triage.listing_id == Listing.id)
        .where(Listing.is_active.is_(True), _unseen()),
        filters,
    )


router = APIRouter()
_settings = settings_of


# --------------------------------------------------------------------------- auth


def _setup_validation_error(username: str, password: str, confirmation: str) -> str | None:
    """Return the first validation message for the setup form, or ``None``."""
    if not SETUP_USERNAME_RE.fullmatch(username):
        return "Usuário inválido: use de 3 a 64 caracteres (letras, números, ., _, -)."
    if password != confirmation:
        return "As senhas não conferem."
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"A senha precisa ter pelo menos {MIN_PASSWORD_LENGTH} caracteres."
    if password == username:
        return "A senha não pode ser igual ao usuário."
    return None


def _setup_error(
    request: Request, message: str, username: str = "", status_code: int = 400
) -> Response:
    response = templates.TemplateResponse(
        request,
        SETUP_TEMPLATE,
        {
            "csrf": csrf_token(request),
            "error": message,
            "username": username,
            "min_password": MIN_PASSWORD_LENGTH,
        },
        status_code=status_code,
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/setup", response_class=HTMLResponse)
def setup_page(request: Request) -> Response:
    """Render the one-time administrator setup form."""
    if request.app.state.setup_state.configured():
        return RedirectResponse(LOGIN_PATH, status_code=303)
    response = templates.TemplateResponse(
        request,
        SETUP_TEMPLATE,
        {
            "csrf": csrf_token(request),
            "error": None,
            "username": "",
            "min_password": MIN_PASSWORD_LENGTH,
        },
    )
    response.headers["Cache-Control"] = "no-store"
    return response


def _setup_values(form) -> tuple[str, str, str, str, str]:
    """Extract the setup form values without trusting their types."""
    return (
        str(form.get("csrf") or ""),
        str(form.get("username") or ""),
        str(form.get("password") or ""),
        str(form.get("confirmation") or ""),
        str(form.get("token") or ""),
    )


def _setup_token_valid(request: Request, token: str) -> bool:
    expected = request.app.state.setup_token
    return bool(expected) and stdlib_secrets.compare_digest(
        token.encode("utf-8"), expected.encode("utf-8")
    )


def _setup_complete(
    request: Request,
    settings: Settings,
    username: str,
    keys: tuple[str, ...],
    limiter: LoginLimiter,
) -> None:
    for key in keys:
        limiter.reset(key)
    request.app.state.setup_state.mark_configured()
    request.app.state.setup_token = None
    remove_secret(Path(settings.state_dir) / SETUP_TOKEN_FILENAME)
    request.app.state.session_epoch.rotate()
    request.session.clear()
    logger.warning("administrator account %s created through the setup screen", username)


@router.post("/setup", response_class=HTMLResponse)
async def setup(request: Request) -> Response:
    """Create the administrator account and leave setup mode."""
    form = await request.form()
    csrf, username, password, confirmation, token = _setup_values(form)
    verify_csrf(request, csrf)
    if request.app.state.setup_state.configured():
        return RedirectResponse(LOGIN_PATH, status_code=303)

    settings = _settings(request)
    limiter: LoginLimiter = request.app.state.login_limiter
    keys = login_keys(request.client.host if request.client else None, "setup")
    wait = max(limiter.locked_for(key) for key in keys)
    if wait > 0:
        return _setup_error(
            request,
            f"Muitas tentativas. Tente novamente em {int(wait) + 1}s.",
            username,
            status_code=429,
        )

    username = username.strip()
    validation_error = _setup_validation_error(username, password, confirmation)
    if validation_error is not None:
        return _setup_error(request, validation_error, username)
    if not _setup_token_valid(request, token):
        for key in keys:
            limiter.register_failure(key)
        return _setup_error(request, "Token de configuração inválido.", username)

    try:
        created = await run_in_threadpool(create_admin, settings, username, password)
    except ValueError:
        return _setup_error(request, "Senha inválida.", username)
    if not created:
        request.app.state.setup_state.mark_configured()
        return RedirectResponse(LOGIN_PATH, status_code=303)

    _setup_complete(request, settings, username, keys, limiter)
    return RedirectResponse(LOGIN_PATH, status_code=303)


@router.get(LOGIN_PATH, response_class=HTMLResponse)
def login_page(request: Request) -> Response:
    if request.session.get("authenticated"):
        return RedirectResponse(HOME_PATH, status_code=303)
    return templates.TemplateResponse(request, LOGIN_TEMPLATE, {"error": None})


@router.post(LOGIN_PATH, response_class=HTMLResponse)
def login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
) -> Response:
    settings = _settings(request)
    limiter: LoginLimiter = request.app.state.login_limiter
    keys = login_keys(request.client.host if request.client else None, username)
    wait = max(limiter.locked_for(key) for key in keys)
    if wait > 0:
        return templates.TemplateResponse(
            request,
            LOGIN_TEMPLATE,
            {"error": f"Muitas tentativas. Tente novamente em {int(wait) + 1}s."},
            status_code=429,
        )
    if verify_admin(settings, username, password):
        for key in keys:
            limiter.reset(key)
        request.session.clear()
        now = time.time()
        request.session["authenticated"] = True
        request.session["epoch"] = request.app.state.session_epoch.current()
        request.session["issued_at"] = now
        request.session["last_seen"] = now
        return RedirectResponse(HOME_PATH, status_code=303)
    for key in keys:
        limiter.register_failure(key)
    return templates.TemplateResponse(
        request, LOGIN_TEMPLATE, {"error": "Usuário ou senha inválidos"}, status_code=401
    )


@router.post("/logout")
def logout(request: Request, _csrf: None = Depends(require_csrf)) -> Response:
    request.app.state.session_epoch.rotate()
    request.session.clear()
    return RedirectResponse(LOGIN_PATH, status_code=303)


# --------------------------------------------------------------------------- listings


@router.get("/", include_in_schema=False)
def home() -> Response:
    return RedirectResponse("/novos")


def _list_page(request: Request, mode: str, title: str, sort: str) -> Response:
    ensure_auth(request)
    settings = _settings(request)
    filters = Filters.from_params(request.query_params)
    try:
        page = min(max(1, int(request.query_params.get("page") or 1)), MAX_PAGE)
    except (ValueError, OverflowError):
        page = 1
    try:
        before_id = int(request.query_params.get("before") or 0) or None
    except (ValueError, OverflowError):
        before_id = None
    cursor = request.query_params.get("cursor")

    partial = bool(request.headers.get("HX-Request"))
    with session_scope(settings) as session:
        fetch_kwargs = {
            "mode": mode,
            "page": page,
            "sort": sort,
            "with_total": not partial,
            "settings": settings,
        }
        if before_id is not None:
            fetch_kwargs["before_id"] = before_id
        if cursor:
            fetch_kwargs["cursor"] = cursor
        cards, has_next, total = fetch_cards(session, filters, **fetch_kwargs)
        # The infinite-scroll partial re-renders cards only: skip the two filter GROUP BYs.
        options = (
            {"neighborhoods": [], "sources": []} if partial else filter_options(session)
        )
        saved_filters = list_saved(session)
        health_banner = banner_message(source_health(session, settings))

    query = filters.as_query()
    if sort == "recent" and cards:
        next_params = [part for part in (query, f"sort={sort}", f"before={cards[-1]['id']}") if part]
    elif sort in {"price", "ppm2"} and cards:
        value = cards[-1].get("price" if sort == "price" else "price_per_sqm")
        token = "null" if value is None else str(value)
        next_params = [part for part in (query, f"sort={sort}", f"cursor={token}:{cards[-1]['id']}") if part]
    else:
        next_params = [part for part in (query, f"sort={sort}", f"page={page + 1}") if part]
    next_url = f"{request.url.path}?{'&'.join(next_params)}"
    bulk = request.query_params.get("bulk")
    bulk = bulk if bulk in BULK_DECISIONS else None
    bulk_count_raw = request.query_params.get("count")
    bulk_count = int(bulk_count_raw) if bulk_count_raw and bulk_count_raw.isdigit() else 0
    bulk_batch = request.query_params.get("batch") if bulk else None
    bulk_undo_raw = request.query_params.get("bulk_undo")
    bulk_undo = int(bulk_undo_raw) if bulk_undo_raw and bulk_undo_raw.isdigit() else None
    context = {
        "request": request,
        "cards": cards,
        "has_next": has_next and page < MAX_PAGE,
        "next_url": next_url,
        "total": total,
        "mode": mode,
        "sort": sort,
        "filters": filters,
        "query": query,
        "options": options,
        "saved_filters": saved_filters,
        "health_banner": health_banner,
        "title": title,
        "current_url": f"{request.url.path}?{'&'.join(part for part in (query, f'sort={sort}') if part)}",
        "bulk": bulk,
        "bulk_count": bulk_count,
        "bulk_batch": bulk_batch,
        "bulk_undo": bulk_undo,
        "bulk_action": BULK_ACTIONS.get(bulk) if bulk else None,
        "export_scope": {"novos": "novos", "yes": "yes", "maybe": "maybe", "no": "no"}.get(
            mode, "todos"
        ),
    }
    template = "partials/cards.html" if partial else "list.html"
    return templates.TemplateResponse(request, template, context)


@router.get("/novos", response_class=HTMLResponse)
def novos(request: Request) -> Response:
    ensure_auth(request)
    # An explicit query (including ?limpar=1) suppresses the saved default.
    if not request.query_params:
        settings = _settings(request)
        with session_scope(settings) as session:
            query = default_query(session)
        if query:
            return RedirectResponse(f"/novos?{query}", status_code=303)
    sort = request.query_params.get("sort") or "recent"
    return _list_page(request, "novos", "Novos", sort)


@router.get("/interessados", response_class=HTMLResponse)
def interessados(request: Request) -> Response:
    sort = request.query_params.get("sort") or "price"
    return _list_page(request, "yes", "Interessados", sort)


@router.get("/talvez", response_class=HTMLResponse)
def talvez(request: Request) -> Response:
    sort = request.query_params.get("sort") or "price"
    return _list_page(request, "maybe", "Talvez", sort)


@router.get("/descartados", response_class=HTMLResponse)
def descartados(request: Request) -> Response:
    sort = request.query_params.get("sort") or "recent"
    return _list_page(request, "no", "Descartados", sort)


@router.get("/deck", response_class=HTMLResponse)
def deck(request: Request, background: BackgroundTasks) -> Response:
    ensure_auth(request)
    settings = _settings(request)
    filters = Filters.from_params(request.query_params)
    flash = request.query_params.get("flash")
    failed_id = request.query_params.get("card")
    decided_id = request.query_params.get("decided")
    if failed_id is not None and not (failed_id.isdigit() and len(failed_id) <= 18):
        failed_id = None
    if decided_id is not None and not (decided_id.isdigit() and len(decided_id) <= 18):
        decided_id = None

    with session_scope(settings) as session:
        cards, total = fetch_deck(session, filters, settings=settings)
        cards = _with_failed(session, cards, flash, failed_id, settings)
        options = filter_options(session)
        health_banner = banner_message(source_health(session, settings))

    # The link check runs after the response, so a slow portal never blocks the deck.
    if cards:
        background.add_task(
            _revalidate_off_request, settings, cards[0]["id"], request.app.state.backup
        )

    query = filters.as_query()
    return templates.TemplateResponse(
        request,
        "deck.html",
        {
            "request": request,
            "cards": cards,
            "total": total,
            "mode": "deck",
            "filters": filters,
            "query": query,
            "next_url": f"/deck?{query}" if query else "/deck",
            "options": options,
            "health_banner": health_banner,
            "flash": flash,
            "failed_card_id": failed_id,
            "decided_id": decided_id,
        },
    )


def _listing_lock(listing_id: int):
    """Select a listing for update without locking its nullable ``triage`` outer join.

    ``Listing.triage`` is eager-loaded with ``lazy="joined"``; a bare ``FOR UPDATE`` then
    reaches the nullable side of the LEFT OUTER JOIN and PostgreSQL rejects it, so name the
    locked table explicitly.
    """
    return select(Listing).where(Listing.id == listing_id).with_for_update(of=Listing)


def _revalidate_off_request(settings: Settings, listing_id: int, backup: BackupManager) -> None:
    """Re-check the top card's link without holding a database session during the fetch."""
    try:
        with backup.without_restore(), session_scope(settings) as session:
            generation = backup.generation
            listing = session.get(Listing, listing_id)
            if listing is None or link_is_fresh(listing):
                return
            if listing.source is None or listing.source.type not in PLAIN_HTTP_TYPES:
                return
            identity = (listing.url, listing.source_id, listing.external_id)

        status = probe_status(identity[0], settings)

        # Hold the restore guard until the result transaction has committed.
        with backup.without_restore(), session_scope(settings) as session:
            if backup.generation != generation:
                logger.info(
                    "discarding link check for listing %s: database was restored", listing_id
                )
                return
            listing = session.scalar(_listing_lock(listing_id))
            if listing is None:
                return
            # A restore may reuse the same integer id for a different listing; never apply a
            # result fetched for the old URL to its replacement.
            if (listing.url, listing.source_id, listing.external_id) != identity:
                logger.debug("discarding link check for listing %s: listing changed", listing_id)
                return
            apply_probe(session, listing, status)
    except Exception:  # noqa: BLE001 - the response was already sent; just log it
        logger.warning("link revalidation failed for listing %s", listing_id, exc_info=True)


def _sources_count(session, listing: Listing) -> int:
    """Distinct active sources advertising the same group, for the card badge."""
    key = listing.group_key_override or listing.group_key
    if not key:
        return 1
    count = session.scalar(
        select(func.count(func.distinct(Listing.source_id))).where(
            func.coalesce(Listing.group_key_override, Listing.group_key) == key,
            Listing.is_active.is_(True),
        )
    )
    return count or 1


def _with_failed(
    session, cards: list[dict], flash: str | None, failed_id: str | None, settings: Settings
) -> list[dict]:
    """Bring the card that rejected a decision back to the top, so the user can retry."""
    if not (flash == "error" and failed_id and failed_id.isdigit()):
        return cards
    failed = session.get(Listing, int(failed_id))
    if failed is None:
        return cards
    payload = card_payload(
        failed,
        session.get(Triage, failed.id),
        _sources_count(session, failed),
        insight=insights_for_listing(session, failed, settings),
        median=market_for_listing(session, failed, settings),
    )
    return ([payload] + [card for card in cards if card["id"] != payload["id"]])[:3]


# --------------------------------------------------------------------------- triage


@router.post(
    "/triagem/{listing_id}",
    response_class=HTMLResponse,
    responses={400: {"description": "decisão inválida"}, 404: {"description": LISTING_NOT_FOUND}},
)
def triage(
    listing_id: int,
    request: Request,
    decision: str = Form(...),
    mode: str = Form("novos"),
    next_url: str = Form("", alias="next"),
    _csrf: None = Depends(require_csrf),
) -> Response:
    ensure_auth(request)
    target = _safe_next(next_url)

    if decision not in DECISIONS:
        if target:
            return RedirectResponse(_with_params(target, flash="error", card=listing_id), 303)
        raise HTTPException(status_code=400, detail=INVALID_DECISION)

    settings = _settings(request)
    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            if target:
                return RedirectResponse(_with_params(target, flash="error", card=listing_id), 303)
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)

        row = session.get(Triage, listing_id)
        if row is None:
            row = Triage(listing_id=listing_id)
            session.add(row)

        if decision == "seen":
            row.seen = True
        else:
            row.seen = True
            row.interested = decision
        row.classified_at = utcnow()
        row.updated_at = utcnow()
        session.add(TriageEvent(listing_id=listing_id, decision=decision))
        session.flush()

    labels = {"yes": "Interessa", "no": "Não", "maybe": "Talvez", "seen": "Visto"}

    if target:
        # Plain form post: the browser navigates, so the server owns the whole flow.
        return RedirectResponse(
            _with_params(target, flash=decision, decided=listing_id), 303
        )

    return templates.TemplateResponse(
        request,
        "partials/after_triage.html",
        {"listing_id": listing_id, "label": labels[decision], "mode": mode},
    )


@router.post(
    "/triagem/{listing_id}/undo",
    response_class=HTMLResponse,
    responses={404: {"description": LISTING_NOT_FOUND}},
)
def undo(
    listing_id: int,
    request: Request,
    mode: str = Form("novos"),
    next_url: str = Form("", alias="next"),
    _csrf: None = Depends(require_csrf),
) -> Response:
    ensure_auth(request)
    settings = _settings(request)
    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)

        history = list(
            session.scalars(
                select(TriageEvent)
                .where(
                    TriageEvent.listing_id == listing_id,
                    TriageEvent.decision.in_(DECISIONS),
                )
                .order_by(TriageEvent.created_at.desc(), TriageEvent.id.desc())
                .limit(2)
            )
        )
        previous = history[1] if len(history) > 1 else None
        session.add(TriageEvent(listing_id=listing_id, decision="undo"))

        row = session.get(Triage, listing_id)
        if row is not None:
            if previous is None or previous.decision == "seen":
                row.seen = False
                row.interested = None
                row.classified_at = None
            else:
                row.seen = True
                row.interested = previous.decision
                row.classified_at = previous.created_at
            row.updated_at = utcnow()

        card = card_payload(
            listing,
            row,
            _sources_count(session, listing),
            insight=insights_for_listing(session, listing, settings),
            median=market_for_listing(session, listing, settings),
        )

    target = _safe_next(next_url)
    if target:
        # Plain form post (deck banner): go back to the deck after undoing.
        return RedirectResponse(target, 303)

    return templates.TemplateResponse(
        request,
        "partials/undo.html",
        {"card": card, "mode": mode},
    )


# --------------------------------------------------------------------------- bulk triage


def _bulk_token(listings: list[Listing]) -> str:
    """Stable fingerprint of the previewed ids, so apply refuses a changed set."""
    return hashlib.sha256(",".join(str(listing.id) for listing in listings).encode()).hexdigest()[:16]


@router.post(
    "/triagem/lote/preview",
    response_class=HTMLResponse,
    responses={400: {"description": INVALID_DECISION}},
)
def bulk_preview(
    request: Request,
    q: str = Form(""),
    decision: str = Form(...),
    next_url: str = Form("", alias="next"),
    _csrf: None = Depends(require_csrf),
) -> Response:
    """Show how many unseen listings the bulk decision would touch."""
    ensure_auth(request)
    if decision not in BULK_DECISIONS:
        raise HTTPException(status_code=400, detail=INVALID_DECISION)
    settings = _settings(request)
    filters = Filters.from_query_string(q)
    with session_scope(settings) as session:
        listings = list(session.scalars(_bulk_statement(filters).limit(MAX_BULK + 1)))
    count = len(listings)
    too_many = count > MAX_BULK
    return templates.TemplateResponse(
        request,
        "bulk_confirm.html",
        {
            "request": request,
            "count": count,
            "decision": decision,
            "decision_label": BULK_ACTIONS[decision],
            "q": q,
            "next_url": _safe_next(next_url) or HOME_PATH,
            "filters": filters,
            "too_many": too_many,
            "token": _bulk_token(listings),
            "error": BULK_TOO_MANY.format(limit=MAX_BULK) if too_many else None,
        },
    )


@router.post(
    "/triagem/lote/aplicar",
    responses={400: {"description": INVALID_DECISION}},
)
def bulk_apply(
    request: Request,
    q: str = Form(""),
    token: str = Form(""),
    decision: str = Form(...),
    next_url: str = Form("", alias="next"),
    _csrf: None = Depends(require_csrf),
) -> Response:
    """Apply one decision to every unseen listing matching the filters."""
    ensure_auth(request)
    if decision not in BULK_DECISIONS:
        raise HTTPException(status_code=400, detail=INVALID_DECISION)
    settings = _settings(request)
    filters = Filters.from_query_string(q)
    now = utcnow()
    batch_id = uuid4().hex
    with session_scope(settings) as session:
        listings = list(session.scalars(_bulk_statement(filters).limit(MAX_BULK + 1)))
        if token and token != _bulk_token(listings):
            return templates.TemplateResponse(
                request,
                "bulk_confirm.html",
                {
                    "request": request,
                    "count": len(listings),
                    "decision": decision,
                    "decision_label": BULK_ACTIONS[decision],
                    "q": q,
                    "next_url": _safe_next(next_url) or HOME_PATH,
                    "filters": filters,
                    "too_many": False,
                    "token": _bulk_token(listings),
                    "error": "A lista mudou desde a prévia. Confirme novamente.",
                },
                status_code=409,
            )
        if len(listings) > MAX_BULK:
            return templates.TemplateResponse(
                request,
                "bulk_confirm.html",
                {
                    "request": request,
                    "count": len(listings),
                    "decision": decision,
                    "decision_label": BULK_ACTIONS[decision],
                    "q": q,
                    "next_url": _safe_next(next_url) or HOME_PATH,
                    "filters": filters,
                    "too_many": True,
                    "token": _bulk_token(listings),
                    "error": BULK_TOO_MANY.format(limit=MAX_BULK),
                },
                status_code=400,
            )
        existing_triage = {
            row.listing_id: row
            for row in session.scalars(
                select(Triage).where(Triage.listing_id.in_([listing.id for listing in listings]))
            )
        }
        for listing in listings:
            row = existing_triage.get(listing.id)
            if row is None:
                row = Triage(listing_id=listing.id)
                session.add(row)
            row.seen = True
            row.interested = decision
            row.classified_at = now
            row.updated_at = now
            session.add(TriageEvent(listing_id=listing.id, decision=decision, batch_id=batch_id))
    target = _safe_next(next_url) or HOME_PATH
    return RedirectResponse(
        _with_params(target, bulk=decision, count=len(listings), batch=batch_id), 303
    )


@router.post("/triagem/lote/desfazer/{batch_id}")
def bulk_undo(
    batch_id: str,
    request: Request,
    next_url: str = Form("", alias="next"),
    _csrf: None = Depends(require_csrf),
) -> Response:
    """Undo a bulk decision only where no later classification event exists."""
    ensure_auth(request)
    settings = _settings(request)
    reverted = 0
    with session_scope(settings) as session:
        events = list(
            session.scalars(
                select(TriageEvent)
                .where(TriageEvent.batch_id == batch_id, TriageEvent.decision.in_(BULK_DECISIONS))
                .order_by(TriageEvent.id)
            )
        )
        for event in events:
            row = session.get(Triage, event.listing_id, with_for_update=True)
            latest = session.scalar(
                select(TriageEvent)
                .where(
                    TriageEvent.listing_id == event.listing_id,
                    TriageEvent.decision.in_(DECISIONS | {"undo", "bulk_undo"}),
                )
                .order_by(TriageEvent.created_at.desc(), TriageEvent.id.desc())
                .limit(1)
            )
            if latest is None or latest.id != event.id:
                continue
            if row is not None:
                row.seen = False
                row.interested = None
                row.classified_at = None
                row.updated_at = utcnow()
            session.add(
                TriageEvent(
                    listing_id=event.listing_id,
                    decision="bulk_undo",
                    batch_id=batch_id,
                )
            )
            reverted += 1
    target = _safe_next(next_url) or HOME_PATH
    return RedirectResponse(_with_params(target, bulk_undo=reverted), 303)


# --------------------------------------------------------------------------- detail


def _error_means_gone(error: str | None) -> bool:
    return bool(error) and re.search(r"(?:^|\s)HTTP (?:404|410)(?:\s|$)", error) is not None


def _cached_verdict(session, listing: Listing, current: ListingDetail | None) -> bool | None:
    """Answer from the detail cache, or ``None`` when the page must be fetched again."""
    if current is None:
        return None
    age = utcnow() - _as_aware(current.fetched_at)
    # A cached success is trusted for a week; a cached failure is retried in 10 minutes.
    ttl = DETAIL_TTL if not current.error else DETAIL_RETRY
    if age >= ttl:
        return None
    if _error_means_gone(current.error) and listing.is_active:
        listing.is_active = False
        listing.deactivated_reason = "http_gone"
        session.flush()
    return not listing.is_active


def _fetch_detail_safely(url: str, settings: Settings, listing_id: int, client: httpx2.Client):
    try:
        return fetch_detail(url, settings, client=client), None, False
    except DetailFetchError as exc:
        gone = exc.status in {404, 410}
        logger.info(
            "detail %s for listing %s (HTTP %s)",
            "gone" if gone else "failed",
            listing_id,
            exc.status,
        )
        return None, str(exc)[:500], gone
    except Exception as exc:  # noqa: BLE001 - detail is a nice-to-have
        # Listing URLs are untrusted; keep them out of the logs.
        logger.warning("detail fetch failed for listing %s: %s", listing_id, type(exc).__name__)
        return None, f"{type(exc).__name__}: {exc}"[:500], False


def _store_detail(session, listing_id: int, info, error: str | None, gone: bool) -> None:
    row = session.get(ListingDetail, listing_id)
    if row is None:
        row = ListingDetail(listing_id=listing_id)
        session.add(row)
    if info is not None:
        row.title = info.title
        row.description = info.description
        row.photos = info.photos
        row.condo_fee = info.condo_fee or row.condo_fee
        row.iptu = info.iptu or row.iptu
        row.area_land = info.area_land or row.area_land
        row.error = None
    else:
        row.error = error
    row.fetched_at = utcnow()

    listing = session.get(Listing, listing_id)
    if listing is not None:
        if gone:
            listing.is_active = False
            listing.deactivated_reason = "http_gone"
            listing.link_checked_at = utcnow()
        elif info is not None:
            listing.is_active = True
            listing.deactivated_reason = None


def _ensure_detail(
    settings: Settings, listing_id: int, client: httpx2.Client, backup: BackupManager
) -> bool:
    """Fetch the listing page once (7-day TTL); return True when the listing is gone."""
    with backup.without_restore(), session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            return False
        verdict = _cached_verdict(session, listing, session.get(ListingDetail, listing_id))
        if verdict is not None:
            return verdict
        url = listing.url
        identity = (listing.url, listing.source_id, listing.external_id)
        generation = backup.generation

    info, error, gone = _fetch_detail_safely(url, settings, listing_id, client)

    with backup.without_restore(), session_scope(settings) as session:
        if backup.generation != generation:
            return False
        listing = session.get(Listing, listing_id)
        if listing is None or (listing.url, listing.source_id, listing.external_id) != identity:
            return False
        _store_detail(session, listing_id, info, error, gone)
    return gone


def _as_aware(value):
    from datetime import UTC

    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


@router.get(
    "/imovel/{listing_id}",
    response_class=HTMLResponse,
    responses={404: {"description": LISTING_NOT_FOUND}},
)
def detail(listing_id: int, request: Request) -> Response:
    """Instant view: everything already stored locally, no external fetch."""
    ensure_auth(request)
    settings = _settings(request)

    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)
        detail_row = session.get(ListingDetail, listing_id)
        verdict = _cached_verdict(session, listing, detail_row)
        triage_row = session.get(Triage, listing_id)
        photos = list(detail_row.photos) if detail_row and detail_row.photos else list(
            listing.photos or []
        )
        group = []
        key = listing.group_key_override or listing.group_key
        if key:
            group = list(
                session.scalars(
                    select(Listing)
                    .where(
                        effective_group_key() == key,
                        Listing.is_active.is_(True),
                        Listing.id != listing.id,
                    )
                    .order_by(Listing.price.asc().nulls_last())
                )
            )
        history = list(
            session.scalars(
                select(PriceHistory)
                .where(PriceHistory.listing_id == listing_id)
                .order_by(PriceHistory.seen_at, PriceHistory.id)
            )
        )
        description = (detail_row.description if detail_row else None) or listing.description or ""
        context = {
            "request": request,
            "listing": listing,
            "detail": detail_row,
            "triage": triage_row,
            "photos": photos,
            "group": group,
            "history": history,
            "description": description,
            "gone": verdict is True or not listing.is_active,
            "enriched": detail_row is not None,
        }

    return templates.TemplateResponse(request, "detail.html", context)


@router.get(
    "/imovel/{listing_id}/extra",
    response_class=HTMLResponse,
    responses={404: {"description": LISTING_NOT_FOUND}},
)
def detail_extra(listing_id: int, request: Request) -> Response:
    """Slow part, fetched in its own request so the page above renders immediately."""
    ensure_auth(request)
    settings = _settings(request)
    gone = _ensure_detail(
        settings, listing_id, request.app.state.detail_client, request.app.state.backup
    )

    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)
        detail_row = session.get(ListingDetail, listing_id)
        triage_row = session.get(Triage, listing_id)

        photos = list(detail_row.photos) if detail_row and detail_row.photos else list(
            listing.photos or []
        )
        group = []
        key = listing.group_key_override or listing.group_key
        if key:
            group = list(
                session.scalars(
                    select(Listing)
                    .where(
                        effective_group_key() == key,
                        Listing.is_active.is_(True),
                        Listing.id != listing.id,
                    )
                    .order_by(Listing.price.asc().nulls_last())
                )
            )
        history = list(
            session.scalars(
                select(PriceHistory)
                .where(PriceHistory.listing_id == listing_id)
                .order_by(PriceHistory.seen_at, PriceHistory.id)
            )
        )

        merge_search = request.query_params.get("mesclar_busca", "").strip()[:120]
        context = {
            "request": request,
            "listing": listing,
            "detail": detail_row,
            "triage": triage_row,
            "photos": photos,
            "group": group,
            "merge_search": merge_search,
            "merge_targets": merge_targets(session, listing_id, merge_search),
            "history": history,
            "description": (detail_row.description if detail_row else None)
            or listing.description
            or "",
            "gone": gone or not listing.is_active,
            "enriched": True,
        }

    return templates.TemplateResponse(request, "partials/detail_extra.html", context)


# --------------------------------------------------------------------------- images


def _export_scope(request: Request) -> str:
    scope = request.query_params.get("scope") or "todos"
    return scope if scope in SCOPES else "todos"


def _csv_stream(settings: Settings, filters: Filters, scope: str) -> Iterator[str]:
    with streaming_session(settings) as session:
        yield "\ufeff"
        yield from iter_csv(session, filters, scope)


def _json_stream(settings: Settings, filters: Filters, scope: str) -> Iterator[str]:
    with streaming_session(settings) as session:
        yield from iter_json(session, filters, scope)


@router.get("/export.csv")
def export_csv(request: Request) -> Response:
    """Every field of every matching listing, as CSV (pt-BR friendly: ';' + BOM)."""
    ensure_auth(request)
    settings = _settings(request)
    filters = Filters.from_params(request.query_params)
    return StreamingResponse(
        _csv_stream(settings, filters, _export_scope(request)),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="imoveis.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/export.json")
def export_json(request: Request) -> Response:
    """Same data as the CSV, as JSON."""
    ensure_auth(request)
    settings = _settings(request)
    filters = Filters.from_params(request.query_params)
    return StreamingResponse(
        _json_stream(settings, filters, _export_scope(request)),
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="imoveis.json"',
            "Cache-Control": "no-store",
        },
    )


IMAGE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; sandbox",
}


@router.get("/img", responses={403: {"description": "not authenticated"}})
def image(
    request: Request,
    u: str,
    w: int | None = Query(default=None, ge=1, le=4096),
) -> Response:
    if not request.session.get("authenticated"):
        raise HTTPException(status_code=403, detail="not authenticated")
    proxy: ImageProxy = request.app.state.image_proxy
    try:
        content, media_type = proxy.fetch(u, width=w)
    except ImageURLRejected:
        # Do not log the request URL (untrusted input): the browser network panel shows it.
        logger.warning("image proxy rejected a URL: host or scheme not allowed")
        return Response(
            PLACEHOLDER_SVG,
            media_type="image/svg+xml",
            headers={**IMAGE_HEADERS, "Cache-Control": "private, max-age=3600"},
        )
    except ImageError as exc:
        logger.debug("image proxy unavailable: %s", type(exc).__name__)
        return Response(
            PLACEHOLDER_SVG,
            media_type="image/svg+xml",
            headers={**IMAGE_HEADERS, "Cache-Control": "private, max-age=3600"},
        )
    return Response(
        content,
        media_type=media_type,
        headers={**IMAGE_HEADERS, "Cache-Control": "private, max-age=2592000, immutable"},
    )


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; "
        "base-uri 'self'; form-action 'self'"
    ),
}
# sqladmin and the generated API docs ship inline scripts of their own; keep them out of the
# application CSP without weakening the triage UI.
NO_SECURITY_HEADERS_PREFIXES = ("/admin", "/docs", "/redoc", "/openapi.json")


INVALID_ORIGIN = "Origem inválida"


def _maintenance_guard(manager: BackupManager):
    """Block the UI while a backup restore is running."""

    async def middleware(request: Request, call_next):
        path = request.url.path
        if path == "/readyz":
            if manager.maintenance.is_set() or manager.flag.exists():
                return JSONResponse(
                    {"status": "unavailable", "reason": "backup restore in progress"},
                    status_code=503,
                )
            return await call_next(request)
        allowed = (
            path.startswith("/backup")
            or path.startswith("/static")
            or path in {"/healthz", "/login", "/setup"}
        )
        if (manager.maintenance.is_set() or manager.flag.exists()) and not allowed:
            return HTMLResponse(
                "<h1>Manutenção</h1><p>Restauração de backup em andamento. "
                "Tente novamente em instantes.</p>",
                status_code=503,
            )
        return await call_next(request)

    return middleware


def _request_too_large(request: Request) -> bool:
    """Cap write bodies; backup uploads have their own limit."""
    if request.url.path.startswith("/backup"):
        return False
    limit = ADMIN_BODY_LIMIT if request.url.path.startswith("/admin") else WEB_BODY_LIMIT
    length = request.headers.get("content-length", "")
    return length.isdigit() and int(length) > limit


def _origin_allowed(request: Request, allowed_origins: set[str]) -> bool:
    """Apply the Origin and Fetch Metadata checks to a write request."""
    site = request.headers.get("sec-fetch-site", "").lower()
    origin = request.headers.get("origin")
    if site == "cross-site":
        return False
    if origin and origin != "null":
        host = request.headers.get("host", "").lower()
        return urlsplit(origin).netloc.lower() in {host, *allowed_origins}
    if origin == "null" and site not in {"same-origin", "none"}:
        # A sandboxed frame can report a null origin; Fetch Metadata still separates
        # same-origin submissions.
        return False
    return True


def _csrf_origin_guard(settings: Settings):
    """Reject oversized bodies and cross-site writes (sqladmin has no token)."""
    allowed_origins = {host.lower() for host in settings.allowed_host_list}

    async def middleware(request: Request, call_next):
        if request.method in UNSAFE_METHODS:
            if _request_too_large(request):
                return HTMLResponse("Requisição muito grande", status_code=413)
            if not _origin_allowed(request, allowed_origins):
                return HTMLResponse(INVALID_ORIGIN, status_code=403)
        return await call_next(request)

    return middleware


def _security_headers(settings: Settings):
    """Attach the baseline headers; skip CSP only for the admin and API docs."""

    async def middleware(request: Request, call_next):
        response = await call_next(request)
        skip_csp = request.url.path.startswith(NO_SECURITY_HEADERS_PREFIXES)
        for name, value in SECURITY_HEADERS.items():
            if skip_csp and name == "Content-Security-Policy":
                continue
            response.headers.setdefault(name, value)
        if settings.session_https_only:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response

    return middleware


def build_web(
    app: FastAPI,
    settings: Settings,
    login_limiter: LoginLimiter | None = None,
    session_epoch: SessionEpoch | None = None,
    setup_state: SetupState | None = None,
) -> None:
    epoch = session_epoch or SessionEpoch(Path(settings.state_dir) / EPOCH_FILENAME)
    state = setup_state or initialize_setup(settings)
    app.add_middleware(
        SessionIdleMiddleware,
        epoch=epoch,
        idle_seconds=settings.session_idle_seconds,
        max_age_seconds=settings.session_max_age_seconds,
    )
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.admin_secret_key,
        session_cookie=settings.session_cookie,
        max_age=settings.session_max_age_seconds,
        same_site="lax",
        https_only=settings.session_https_only,
    )
    app.add_middleware(RequestGuardMiddleware, secure=settings.session_https_only)
    # Outside the CSRF/session stack: an unconfigured app must redirect before any admin
    # form validation runs. The setup page itself is allowed through to the inner stack.
    app.add_middleware(SetupGuardMiddleware, state=state)
    manager = BackupManager(settings)
    # Inner to TrustedHost: the host check still runs before the maintenance response.
    app.middleware("http")(_maintenance_guard(manager))
    if settings.allowed_host_list:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_host_list)
    app.state.settings = settings
    app.state.backup = manager
    app.state.session_epoch = epoch
    app.state.login_limiter = login_limiter or LoginLimiter()
    app.state.detail_client = httpx2.Client(
        headers={
            "User-Agent": settings.user_agent,
            "Accept-Language": "pt-BR,pt;q=0.9",
        },
        follow_redirects=True,
        timeout=settings.request_timeout,
        transport=PinnedTransport(),
        event_hooks=guarded_event_hooks(),
    )
    app.include_router(backup_router)
    app.include_router(status_router)
    app.include_router(telegram_router)
    app.include_router(notes_router)
    app.include_router(saved_filters_router)
    app.include_router(groups_router)
    app.middleware("http")(_csrf_origin_guard(settings))
    app.middleware("http")(_security_headers(settings))
    app.state.image_proxy = ImageProxy(settings, cache_dir=Path(settings.images_cache_dir))
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
    app.include_router(router)
