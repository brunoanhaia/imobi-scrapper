"""Session inactivity/revocation and request-body/admin-CSRF guards."""

from __future__ import annotations

import html as html_module
import secrets
import time
from urllib.parse import parse_qs

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..sessions import SessionEpoch

SESSION_TOUCH_SECONDS = 60.0
ADMIN_CSRF_COOKIE = "admin_csrf"
ADMIN_CSRF_HOST_COOKIE = "__Host-admin_csrf"
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
ADMIN_SKIP_PARTS = ("/admin/statics", "/export", "/ajax/", "/file/")
WEB_BODY_LIMIT = 128 * 1024
ADMIN_BODY_LIMIT = 2 * 1024 * 1024


class SessionIdleMiddleware(BaseHTTPMiddleware):
    """Enforce the idle timeout and the server-side session epoch."""

    SKIP_PREFIXES = ("/static", "/img", "/healthz", "/readyz", "/admin/statics")

    def __init__(
        self,
        app: ASGIApp,
        epoch: SessionEpoch,
        idle_seconds: int,
        touch_seconds: float = SESSION_TOUCH_SECONDS,
    ) -> None:
        """Store the epoch store and timeouts."""
        super().__init__(app)
        self.epoch = epoch
        self.idle_seconds = idle_seconds
        self.touch_seconds = touch_seconds

    async def dispatch(self, request: Request, call_next):
        """Clear a session that is expired, from another epoch, or inactive too long."""
        session = request.session
        if session.get("authenticated") and not request.url.path.startswith(self.SKIP_PREFIXES):
            now = time.time()
            current = self.epoch.current()
            try:
                seen = float(session.get("last_seen", 0))
            except (TypeError, ValueError):
                seen = 0
            if session.get("epoch") is None or "last_seen" not in session:
                # Sessions created before this middleware was deployed are upgraded once.
                session["epoch"] = current
                session["last_seen"] = now
            elif session["epoch"] != current:
                session.clear()
            elif now - seen > self.idle_seconds:
                session.clear()
            elif now - seen > self.touch_seconds:
                session["last_seen"] = now
        return await call_next(request)


class RequestGuardMiddleware:
    """Bound request bodies (including chunked ones) and protect sqladmin from CSRF.

    sqladmin templates are not ours, so a double-submit token is injected into every admin
    form by a small script; the value lives in a host-only cookie (``__Host-`` on HTTPS) and is
    validated against the submitted field or ``X-CSRF-Token`` header.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        secure: bool,
        web_limit: int = WEB_BODY_LIMIT,
        admin_limit: int = ADMIN_BODY_LIMIT,
    ) -> None:
        """Store limits and the admin cookie name."""
        self.app = app
        self.secure = secure
        self.cookie_name = ADMIN_CSRF_HOST_COOKIE if secure else ADMIN_CSRF_COOKIE
        self.web_limit = web_limit
        self.admin_limit = admin_limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Read and replay unsafe bodies, validate admin CSRF and inject the admin token."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        method = scope.get("method", "GET").upper()
        if method in UNSAFE_METHODS and not path.startswith("/backup/restore"):
            limit = self.admin_limit if path.startswith("/admin") else self.web_limit
            body, too_large, disconnected = await self._read_body(receive, limit)
            if disconnected:
                return
            if too_large:
                await PlainTextResponse("Requisição muito grande", status_code=413)(
                    scope, receive, send
                )
                return
            if path.startswith("/admin") and not self._admin_token_ok(scope, body):
                await PlainTextResponse("CSRF inválido", status_code=403)(scope, receive, send)
                return
            replayed = False

            async def replay() -> Message:
                nonlocal replayed
                if replayed:
                    return await receive()
                replayed = True
                return {"type": "http.request", "body": body, "more_body": False}

            await self.app(scope, replay, send)
            return
        if method == "GET" and path == "/admin/logout":
            query = parse_qs(scope.get("query_string", b"").decode("latin-1"))
            if not self._token_matches(scope, (query.get("csrf") or [""])[0]):
                await PlainTextResponse("CSRF inválido", status_code=403)(scope, receive, send)
                return
        if (
            method == "GET"
            and path.startswith("/admin")
            and not any(part in path for part in ADMIN_SKIP_PARTS)
        ):
            await self._inject_admin(scope, receive, send)
            return
        await self.app(scope, receive, send)

    @staticmethod
    async def _read_body(receive: Receive, limit: int) -> tuple[bytes, bool, bool]:
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return b"", False, True
            if message["type"] != "http.request":
                continue
            body.extend(message.get("body", b""))
            if len(body) > limit:
                return b"", True, False
            if not message.get("more_body", False):
                return bytes(body), False, False

    @staticmethod
    def _header(scope: Scope, name: str) -> str:
        target = name.encode("latin-1").lower()
        for key, value in scope.get("headers", []):
            if key.lower() == target:
                return value.decode("latin-1")
        return ""

    def _token_matches(self, scope: Scope, submitted: str) -> bool:
        expected = Request(scope).cookies.get(self.cookie_name) or ""
        if not expected or not submitted:
            return False
        return secrets.compare_digest(expected.encode("utf-8"), submitted.encode("utf-8"))

    def _admin_token_ok(self, scope: Scope, body: bytes) -> bool:
        submitted = self._header(scope, "x-csrf-token")
        if not submitted:
            content_type = self._header(scope, "content-type").split(";", 1)[0].strip().lower()
            if content_type == "application/x-www-form-urlencoded":
                fields = parse_qs(body.decode("utf-8", "replace"), keep_blank_values=True)
                submitted = (fields.get("csrf") or [""])[0]
        return self._token_matches(scope, submitted)

    async def _inject_admin(self, scope: Scope, receive: Receive, send: Send) -> None:
        existing = Request(scope).cookies.get(self.cookie_name) or ""
        token = existing or secrets.token_urlsafe(32)
        await self.app(scope, receive, self._injecting_send(send, token, not existing))

    def _injecting_send(self, send: Send, token: str, set_cookie: bool):
        state: dict[str, object] = {"passthrough": False, "start": None, "body": bytearray()}

        async def wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                content_type = _header_bytes(headers, b"content-type")
                encoding = _header_bytes(headers, b"content-encoding")
                if message["status"] != 200 or not content_type.startswith(b"text/html") or encoding:
                    state["passthrough"] = True
                    await send(message)
                    return
                state["start"] = message
                return
            if message["type"] != "http.response.body":
                await send(message)
                return
            if state["passthrough"]:
                await send(message)
                return
            body = state["body"]
            assert isinstance(body, bytearray)
            body.extend(message.get("body", b""))
            if message.get("more_body", False):
                return
            start = state["start"]
            if not isinstance(start, dict):
                await send(message)
                return
            document = _inject_admin_token(body.decode("utf-8", "replace"), token)
            data = document.encode("utf-8")
            headers = [
                (key, value)
                for key, value in start.get("headers", [])
                if key.lower() not in {b"content-length", b"transfer-encoding"}
            ]
            headers.append((b"content-length", str(len(data)).encode("latin-1")))
            if set_cookie:
                cookie = f"{self.cookie_name}={token}; Path=/; HttpOnly; SameSite=Lax"
                if self.secure:
                    cookie += "; Secure"
                headers.append((b"set-cookie", cookie.encode("latin-1")))
            await send({"type": "http.response.start", "status": 200, "headers": headers})
            await send({"type": "http.response.body", "body": data, "more_body": False})

        return wrapper


def _header_bytes(headers: list[tuple[bytes, bytes]], name: bytes) -> bytes:
    for key, value in headers:
        if key.lower() == name:
            return value.lower()
    return b""


ADMIN_SCRIPT = """
<noscript><p>Ative o JavaScript para enviar formulários do back office.</p></noscript>
<script>
(function () {
  var meta = document.querySelector('meta[name="admin-csrf-token"]');
  if (!meta) return;
  function add(form) {
    if (!form || form.tagName !== 'FORM') return;
    if ((form.getAttribute('method') || 'get').toLowerCase() !== 'post') return;
    if (form.querySelector('input[name="csrf"]')) return;
    var input = document.createElement('input');
    input.type = 'hidden';
    input.name = 'csrf';
    input.value = meta.content;
    form.appendChild(input);
  }
  document.addEventListener('submit', function (event) { add(event.target); }, true);
  document.querySelectorAll('form').forEach(add);
  document.querySelectorAll('a[href*="/logout"]').forEach(function (link) {
    try {
      var url = new URL(link.href, location.origin);
      url.searchParams.set('csrf', meta.content);
      link.href = url.toString();
    } catch (e) {}
  });
})();
</script>
"""


def _inject_admin_token(document: str, token: str) -> str:
    meta = f'<meta name="admin-csrf-token" content="{html_module.escape(token, quote=True)}">'
    if "</head>" in document:
        document = document.replace("</head>", meta + "</head>", 1)
    else:
        document = meta + document
    if "</body>" in document:
        document = document.replace("</body>", ADMIN_SCRIPT + "</body>", 1)
    else:
        document += ADMIN_SCRIPT
    return document
