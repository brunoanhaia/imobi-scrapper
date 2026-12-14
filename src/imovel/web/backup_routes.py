"""Routes for the on-demand database backup page."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from ..admin_account import verify_admin_password
from ..auth import login_keys
from ..backup import BackupBusy, BackupError, BackupManager
from .common import CSRF_INVALID, csrf_token, ensure_auth, settings_of, templates, verify_csrf

BACKUP_TEMPLATE = "backup.html"
BACKUP_DISABLED = "backup desabilitado"
NOT_FOUND = "backup não encontrado"


def _context(request: Request, **extra: object) -> dict:
    manager: BackupManager = request.app.state.backup
    settings = settings_of(request)
    context: dict[str, object] = {
        "request": request,
        "csrf": csrf_token(request),
        "safety": manager.safety_dumps(),
        "max_mb": settings.backup_max_upload_mb,
        "error": None,
        "ok": None,
    }
    context.update(extra)
    return context


def _error_page(request: Request, message: str, status_code: int = 400) -> Response:
    return templates.TemplateResponse(
        request, BACKUP_TEMPLATE, _context(request, error=message), status_code=status_code
    )


def _save_upload(file: UploadFile, limit: int, directory: Path) -> Path:
    """Copy the uploaded archive to a temporary file, enforcing the size limit."""
    handle, name = tempfile.mkstemp(prefix="imovel-upload-", suffix=".dump", dir=directory)
    path = Path(name)
    total = 0
    completed = False
    try:
        with os.fdopen(handle, "wb") as destination:
            while chunk := file.file.read(1024 * 1024):
                total += len(chunk)
                if total > limit:
                    raise BackupError(f"arquivo maior que {limit // (1024 * 1024)} MB")
                destination.write(chunk)
        completed = True
    finally:
        if not completed:
            path.unlink(missing_ok=True)
    return path


def _restore_keys(request: Request) -> tuple:
    limiter = request.app.state.login_limiter
    keys = login_keys(request.client.host if request.client else None, "restore")
    return limiter, keys


def _restore_lockout(request: Request) -> Response | None:
    limiter, keys = _restore_keys(request)
    wait = max(limiter.locked_for(key) for key in keys)
    if wait <= 0:
        return None
    return _error_page(
        request,
        f"Muitas tentativas. Tente novamente em {int(wait) + 1}s.",
        status_code=429,
    )


def _verify_restore_password(request: Request, settings, password: str) -> Response | None:
    limiter, keys = _restore_keys(request)
    if verify_admin_password(settings, password):
        for key in keys:
            limiter.reset(key)
        return None
    for key in keys:
        limiter.register_failure(key)
    return _error_page(request, "Senha do admin incorreta.")


router = APIRouter()


@router.get(
    "/backup",
    response_class=HTMLResponse,
    responses={404: {"description": BACKUP_DISABLED}},
)
def backup_page(request: Request) -> Response:
    ensure_auth(request)
    if not settings_of(request).backup_enabled:
        raise HTTPException(status_code=404, detail=BACKUP_DISABLED)
    ok = "Backup restaurado com sucesso." if request.query_params.get("ok") else None
    return templates.TemplateResponse(request, BACKUP_TEMPLATE, _context(request, ok=ok))


@router.post(
    "/backup/download",
    responses={400: {"description": CSRF_INVALID}, 404: {"description": BACKUP_DISABLED}},
)
def backup_download(request: Request, csrf: str = Form(...)) -> Response:
    ensure_auth(request)
    if not settings_of(request).backup_enabled:
        raise HTTPException(status_code=404, detail=BACKUP_DISABLED)
    verify_csrf(request, csrf)
    manager: BackupManager = request.app.state.backup
    try:
        path, filename = manager.create_download()
    except BackupBusy as error:
        return templates.TemplateResponse(
            request, BACKUP_TEMPLATE, _context(request, error=str(error)), status_code=409
        )
    except (BackupError, OSError) as error:
        return _error_page(request, str(error))
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=filename,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        background=BackgroundTask(path.unlink, missing_ok=True),
    )


@router.post(
    "/backup/restore",
    response_class=HTMLResponse,
    responses={400: {"description": CSRF_INVALID}, 404: {"description": BACKUP_DISABLED}},
)
async def backup_restore(
    request: Request,
    file: Annotated[UploadFile, File()],
    password: str = Form(...),
    confirmation: str = Form(...),
    csrf: str = Form(...),
) -> Response:
    ensure_auth(request)
    settings = settings_of(request)
    if not settings.backup_enabled:
        raise HTTPException(status_code=404, detail=BACKUP_DISABLED)
    verify_csrf(request, csrf)
    locked = _restore_lockout(request)
    if locked is not None:
        return locked
    if confirmation.strip().upper() != "RESTAURAR":
        return _error_page(request, "Digite RESTAURAR para confirmar a substituição dos dados.")
    rejected = _verify_restore_password(request, settings, password)
    if rejected is not None:
        return rejected

    manager: BackupManager = request.app.state.backup
    limit = settings.backup_max_upload_mb * 1024 * 1024
    if file.size is not None and file.size > limit:
        return _error_page(request, f"Arquivo maior que {settings.backup_max_upload_mb} MB.")
    try:
        path = await run_in_threadpool(_save_upload, file, limit, manager.directory)
    except (BackupError, OSError) as error:
        return _error_page(request, f"não foi possível ler o arquivo: {error}")
    try:
        await run_in_threadpool(manager.validate, path)
        await run_in_threadpool(manager.restore, path)
    except BackupBusy as error:
        return _error_page(request, str(error), status_code=409)
    except BackupError as error:
        return _error_page(request, str(error))
    finally:
        path.unlink(missing_ok=True)
    return RedirectResponse("/backup?ok=1", status_code=303)


@router.post(
    "/backup/safety/{name}/restore",
    response_class=HTMLResponse,
    responses={400: {"description": CSRF_INVALID}, 404: {"description": NOT_FOUND}},
)
async def backup_safety_restore(
    name: str,
    request: Request,
    password: str = Form(...),
    confirmation: str = Form(...),
    csrf: str = Form(...),
) -> Response:
    """Restore one of the safety dumps without a round-trip download/upload."""
    ensure_auth(request)
    settings = settings_of(request)
    if not settings.backup_enabled:
        raise HTTPException(status_code=404, detail=BACKUP_DISABLED)
    verify_csrf(request, csrf)
    locked = _restore_lockout(request)
    if locked is not None:
        return locked
    if confirmation.strip().upper() != "RESTAURAR":
        return _error_page(request, "Digite RESTAURAR para confirmar a substituição dos dados.")
    rejected = _verify_restore_password(request, settings, password)
    if rejected is not None:
        return rejected
    manager: BackupManager = request.app.state.backup
    path = manager.safety_path(name)
    if path is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    try:
        await run_in_threadpool(manager.restore, path)
    except BackupBusy as error:
        return _error_page(request, str(error), status_code=409)
    except BackupError as error:
        return _error_page(request, str(error))
    return RedirectResponse("/backup?ok=1", status_code=303)


@router.get("/backup/safety/{name}", responses={404: {"description": NOT_FOUND}})
def backup_safety(name: str, request: Request) -> Response:
    ensure_auth(request)
    if not settings_of(request).backup_enabled:
        raise HTTPException(status_code=404, detail=BACKUP_DISABLED)
    path = request.app.state.backup.safety_path(name)
    if path is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=name,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
