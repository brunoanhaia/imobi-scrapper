"""Authenticated image proxy endpoint."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response

from ..app_settings import app_login_required
from ..imaging import ImageError, ImageProxy, ImageURLRejected
from .common import settings_of

logger = logging.getLogger(__name__)
router = APIRouter()

try:
    PLACEHOLDER_BYTES = Path(__file__).with_name("static").joinpath("placeholder.svg").read_bytes()
except OSError:  # pragma: no cover - the asset ships with the package
    PLACEHOLDER_BYTES = b""

IMAGE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; sandbox",
}
PLACEHOLDER_HEADERS = {**IMAGE_HEADERS, "Cache-Control": "no-store"}


@router.get("/img", responses={403: {"description": "not authenticated"}})
def image(
    request: Request,
    u: str,
    w: Annotated[int | None, Query(ge=1, le=4096)] = None,
) -> Response:
    """Proxy an allowlisted image so the browser never talks to the portal directly."""
    if not request.session.get("authenticated") and app_login_required(settings_of(request)):
        raise HTTPException(status_code=403, detail="not authenticated")
    proxy: ImageProxy = request.app.state.image_proxy
    try:
        content, media_type = proxy.fetch(u, width=w)
    except ImageURLRejected:
        logger.warning("image proxy rejected a URL: host or scheme not allowed")
        return Response(
            PLACEHOLDER_BYTES,
            media_type="image/svg+xml",
            headers=PLACEHOLDER_HEADERS,
        )
    except ImageError as exc:
        logger.debug("image proxy unavailable: %s", type(exc).__name__)
        return Response(
            PLACEHOLDER_BYTES,
            media_type="image/svg+xml",
            headers=PLACEHOLDER_HEADERS,
        )
    return Response(
        content,
        media_type=media_type,
        headers={**IMAGE_HEADERS, "Cache-Control": "private, max-age=2592000, immutable"},
    )
