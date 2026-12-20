"""On-demand backup API: download, restore and safety dumps."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from ..admin_account import verify_admin_password
from ..auth import login_keys
from ..backup import BackupBusy, BackupError, BackupManager
from .common import ensure_admin_auth, require_csrf, settings_of

router = APIRouter()
BACKUP_DISABLED = "backup desabilitado"
NOT_FOUND = "backup não encontrado"


class SafetyRestoreBody(BaseModel):
    """Confirmation and credentials for a safety restore."""

    password: str = ""
    confirmation: str = ""


def _manager(request: Request) -> BackupManager:
    if not settings_of(request).backup_enabled:
        raise HTTPException(status_code=404, detail=BACKUP_DISABLED)
    return request.app.state.backup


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


def _check_restore_allowed(request: Request, password: str) -> None:
    """Apply the shared restore throttling and verify the admin password."""
    limiter, keys = _restore_keys(request)
    wait = max(limiter.locked_for(key) for key in keys)
    if wait > 0:
        raise HTTPException(
            status_code=429,
            detail=f"Muitas tentativas. Tente novamente em {int(wait) + 1}s.",
        )
    settings = settings_of(request)
    if verify_admin_password(settings, password):
        for key in keys:
            limiter.reset(key)
        return
    for key in keys:
        limiter.register_failure(key)
    raise HTTPException(status_code=400, detail="Senha do admin incorreta.")


def _require_confirmation(confirmation: str) -> None:
    if confirmation.strip().upper() != "RESTAURAR":
        raise HTTPException(
            status_code=400,
            detail="Digite RESTAURAR para confirmar a substituição dos dados.",
        )


def _safety_payload(manager: BackupManager) -> list[dict]:
    return [
        {
            "name": item["name"],
            "when": item["when"].isoformat(),
            "size": item["size"],
        }
        for item in manager.safety_dumps()
    ]


def _rotate_restored_session(request: Request) -> None:
    """Invalidate other sessions after a restore while keeping this tab signed in."""
    request.session["epoch"] = request.app.state.session_epoch.rotate()


@router.get("/backup", responses={404: {"description": BACKUP_DISABLED}})
def backup_page(request: Request) -> dict:
    """Return backup settings and available safety dumps."""
    ensure_admin_auth(request)
    manager = _manager(request)
    settings = settings_of(request)
    return {
        "safety": _safety_payload(manager),
        "max_mb": settings.backup_max_upload_mb,
        "tz": settings.tz,
    }


@router.post(
    "/backup/download",
    responses={
        400: {"description": "falha ao gerar o backup"},
        404: {"description": BACKUP_DISABLED},
        409: {"description": "backup em andamento"},
    },
)
def backup_download(request: Request) -> Response:
    """Create and download a database dump."""
    ensure_admin_auth(request)
    require_csrf(request)
    manager = _manager(request)
    try:
        path, filename = manager.create_download()
    except BackupBusy as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except (BackupError, OSError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=filename,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        background=BackgroundTask(path.unlink, missing_ok=True),
    )


@router.post(
    "/backup/restore",
    responses={
        400: {"description": "arquivo ou credenciais inválidos"},
        404: {"description": BACKUP_DISABLED},
        409: {"description": "backup em andamento"},
        429: {"description": "muitas tentativas"},
    },
)
async def backup_restore(
    request: Request,
    file: Annotated[UploadFile, File()],
    password: Annotated[str, Form()],
    confirmation: Annotated[str, Form()],
) -> dict:
    """Restore an uploaded database dump."""
    ensure_admin_auth(request)
    require_csrf(request)
    settings = settings_of(request)
    manager = _manager(request)
    _require_confirmation(confirmation)
    _check_restore_allowed(request, password)
    limit = settings.backup_max_upload_mb * 1024 * 1024
    if file.size is not None and file.size > limit:
        raise HTTPException(
            status_code=400,
            detail=f"Arquivo maior que {settings.backup_max_upload_mb} MB.",
        )
    try:
        path = await run_in_threadpool(_save_upload, file, limit, manager.directory)
    except (BackupError, OSError) as error:
        raise HTTPException(status_code=400, detail=f"não foi possível ler o arquivo: {error}") from error
    try:
        await run_in_threadpool(manager.restore, path)
    except BackupBusy as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except BackupError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    finally:
        path.unlink(missing_ok=True)
    _rotate_restored_session(request)
    return {"ok": True, "message": "Backup restaurado com sucesso."}


@router.post(
    "/backup/safety/{name}/restore",
    responses={
        400: {"description": "arquivo ou credenciais inválidos"},
        404: {"description": NOT_FOUND},
        409: {"description": "backup em andamento"},
        429: {"description": "muitas tentativas"},
    },
)
async def backup_safety_restore(name: str, request: Request, body: SafetyRestoreBody) -> dict:
    """Restore one of the safety dumps without a download/upload round-trip."""
    ensure_admin_auth(request)
    require_csrf(request)
    manager = _manager(request)
    _require_confirmation(body.confirmation)
    _check_restore_allowed(request, body.password)
    path = manager.safety_path(name)
    if path is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    try:
        await run_in_threadpool(manager.restore, path)
    except BackupBusy as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except BackupError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    _rotate_restored_session(request)
    return {"ok": True, "message": "Backup restaurado com sucesso."}


@router.get("/backup/safety/{name}", responses={404: {"description": NOT_FOUND}})
def backup_safety(name: str, request: Request) -> Response:
    """Download a named safety dump."""
    ensure_admin_auth(request)
    manager = _manager(request)
    path = manager.safety_path(name)
    if path is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=name,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
