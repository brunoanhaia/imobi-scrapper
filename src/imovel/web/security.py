"""Session inactivity/revocation and request-body/admin-CSRF guards."""

from __future__ import annotations

import html as html_module
import secrets
import time
from urllib.parse import parse_qs

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, RedirectResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..admin_account import SetupState
from ..sessions import SessionEpoch, session_active

SESSION_TOUCH_SECONDS = 60.0
ADMIN_CSRF_COOKIE = "admin_csrf"
ADMIN_CSRF_HOST_COOKIE = "__Host-admin_csrf"
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
ADMIN_STATICS_PATH = "/admin/statics"
ADMIN_SKIP_PARTS = (ADMIN_STATICS_PATH, "/export", "/ajax/", "/file/")
WEB_BODY_LIMIT = 128 * 1024
ADMIN_BODY_LIMIT = 2 * 1024 * 1024


class SessionIdleMiddleware(BaseHTTPMiddleware):
    """Enforce the idle/absolute lifetimes and the server-side session epoch."""

    SKIP_PREFIXES = ("/static", "/assets", "/healthz", "/readyz", ADMIN_STATICS_PATH)
    # Images must still be revoked, but a long gallery must not keep the session alive.
    NO_REFRESH_PREFIXES = ("/img",)

    def __init__(
        self,
        app: ASGIApp,
        epoch: SessionEpoch,
        idle_seconds: int,
        max_age_seconds: int,
        touch_seconds: float = SESSION_TOUCH_SECONDS,
    ) -> None:
        """Store the epoch store and timeouts."""
        super().__init__(app)
        self.epoch = epoch
        self.idle_seconds = idle_seconds
        self.max_age_seconds = max_age_seconds
        self.touch_seconds = touch_seconds

    async def dispatch(self, request: Request, call_next):
        """Clear a session that is expired, from another epoch, or inactive too long."""
        session = request.session
        path = request.url.path
        if not session.get("authenticated") or path.startswith(self.SKIP_PREFIXES):
            return await call_next(request)
        now = time.time()
        if not session_active(
            session, self.epoch.current(), self.idle_seconds, self.max_age_seconds, now
        ):
            session.clear()
        elif not path.startswith(self.NO_REFRESH_PREFIXES):
            if now - float(session["last_seen"]) > self.touch_seconds:
                session["last_seen"] = now
        return await call_next(request)


class SetupGuardMiddleware(BaseHTTPMiddleware):
    """Redirect every request to /setup until the administrator account exists."""

    ALLOWED_PREFIXES = (
        "/setup",
        "/api/setup",
        "/api/session",
        "/static",
        "/assets",
        "/healthz",
        "/readyz",
        "/version",
        "/favicon.ico",
        ADMIN_STATICS_PATH,
    )

    def __init__(self, app: ASGIApp, state: SetupState) -> None:
        """Store the shared setup state."""
        super().__init__(app)
        self.state = state

    async def dispatch(self, request: Request, call_next):
        """Allow the setup page and health checks; redirect everything else."""
        if self.state.configured() or request.url.path.startswith(self.ALLOWED_PREFIXES):
            return await call_next(request)
        if request.url.path.startswith("/api/"):
            return JSONResponse({"detail": "Configuração inicial necessária"}, status_code=409)
        if request.method in {"GET", "HEAD"}:
            return RedirectResponse("/setup", status_code=303)
        return PlainTextResponse("Configuração inicial necessária", status_code=409)


class _ReplayBody:
    """Replay a buffered request body once, then hand control back to the real receive."""

    def __init__(self, receive: Receive, body: bytes) -> None:
        """Store the body and the wrapped receive channel."""
        self._receive = receive
        self._body = body
        self._sent = False

    async def __call__(self) -> Message:
        """Return the buffered body once, then delegate to the server."""
        if self._sent:
            return await self._receive()
        self._sent = True
        return {"type": "http.request", "body": self._body, "more_body": False}


class _AdminInjector:
    """Wrap an ASGI send channel to inject the CSRF meta tag and script into admin HTML."""

    def __init__(
        self,
        send: Send,
        token: str,
        set_cookie: bool,
        cookie_name: str,
        secure: bool,
    ) -> None:
        """Store the token and the response state accumulated across messages."""
        self._send = send
        self._token = token
        self._set_cookie = set_cookie
        self._cookie_name = cookie_name
        self._secure = secure
        self._passthrough = False
        self._start: Message | None = None
        self._body = bytearray()

    async def __call__(self, message: Message) -> None:
        """Route response messages between start, body and passthrough handling."""
        if message["type"] == "http.response.start":
            await self._on_start(message)
        elif message["type"] == "http.response.body":
            await self._on_body(message)
        else:
            await self._send(message)

    async def _on_start(self, message: Message) -> None:
        headers = list(message.get("headers", []))
        content_type = _header_bytes(headers, b"content-type")
        encoding = _header_bytes(headers, b"content-encoding")
        # Inject at any status: sqladmin renders validation failures as HTML forms.
        if not content_type.startswith(b"text/html") or encoding:
            self._passthrough = True
            await self._send(message)
            return
        self._start = message

    async def _on_body(self, message: Message) -> None:
        if self._passthrough:
            await self._send(message)
            return
        self._body.extend(message.get("body", b""))
        if message.get("more_body", False):
            return
        start = self._start
        if start is None:
            await self._send(message)
            return
        await self._finish(start)

    async def _finish(self, start: Message) -> None:
        document = _inject_admin_token(self._body.decode("utf-8", "replace"), self._token)
        data = document.encode("utf-8")
        headers = [
            (key, value)
            for key, value in start.get("headers", [])
            if key.lower() not in {b"content-length", b"transfer-encoding"}
        ]
        headers.append((b"content-length", str(len(data)).encode("latin-1")))
        if self._set_cookie:
            headers.append((b"set-cookie", self._cookie()))
        await self._send(
            {"type": "http.response.start", "status": start.get("status", 200), "headers": headers}
        )
        await self._send({"type": "http.response.body", "body": data, "more_body": False})

    def _cookie(self) -> bytes:
        cookie = f"{self._cookie_name}={self._token}; Path=/; HttpOnly; SameSite=Lax"
        if self._secure:
            cookie += "; Secure"
        return cookie.encode("latin-1")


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
        if method in UNSAFE_METHODS and path not in {"/backup/restore", "/api/backup/restore"}:
            await self._guard_unsafe(scope, receive, send, path)
            return
        if method == "GET" and path == "/admin/logout" and not self._logout_token_ok(scope):
            await PlainTextResponse("CSRF inválido", status_code=403)(scope, receive, send)
            return
        if method == "GET" and self._admin_injectable(path):
            await self._inject_admin(scope, receive, send)
            return
        await self.app(scope, receive, send)

    async def _guard_unsafe(
        self, scope: Scope, receive: Receive, send: Send, path: str
    ) -> None:
        """Bound and replay an unsafe body, validating the admin double-submit token."""
        admin = path.startswith("/admin")
        limit = self.admin_limit if admin else self.web_limit
        body, too_large, disconnected = await self._read_body(receive, limit)
        if disconnected:
            return
        if too_large:
            await PlainTextResponse("Requisição muito grande", status_code=413)(scope, receive, send)
            return
        if admin and not self._admin_token_ok(scope, body):
            await PlainTextResponse("CSRF inválido", status_code=403)(scope, receive, send)
            return
        replay = _ReplayBody(receive, body)
        if not admin:
            await self.app(scope, replay, send)
            return
        # A failed admin login returns a 400 form; inject the token there too so the user can
        # retry without reloading.
        token = Request(scope).cookies.get(self.cookie_name) or ""
        await self.app(scope, replay, self._injecting_send(send, token, False))

    @staticmethod
    def _admin_injectable(path: str) -> bool:
        """Return whether an admin GET response should receive the CSRF form hook."""
        return path.startswith("/admin") and not any(part in path for part in ADMIN_SKIP_PARTS)

    def _logout_token_ok(self, scope: Scope) -> bool:
        query = parse_qs(scope.get("query_string", b"").decode("latin-1"))
        return self._token_matches(scope, (query.get("csrf") or [""])[0])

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
        # Header (AJAX/DELETE), query string (multipart forms, whose body is not parsed here)
        # and the urlencoded field are all accepted.
        submitted = self._header(scope, "x-csrf-token")
        if not submitted:
            query = parse_qs(scope.get("query_string", b"").decode("latin-1"))
            submitted = (query.get("csrf") or [""])[0]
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

    def _injecting_send(self, send: Send, token: str, set_cookie: bool) -> _AdminInjector:
        """Return a send-wrapper that injects the token into admin HTML responses."""
        return _AdminInjector(send, token, set_cookie, self.cookie_name, self.secure)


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
  var token = meta.content;
  function add(form) {
    if (!form || form.tagName !== 'FORM') return;
    if ((form.getAttribute('method') || 'get').toLowerCase() === 'get') return;
    var enctype = (form.getAttribute('enctype') || '').toLowerCase();
    if (enctype.indexOf('multipart/form-data') !== -1) {
      try {
        var url = new URL(form.getAttribute('action') || location.href, location.origin);
        url.searchParams.set('csrf', token);
        form.action = url.toString();
      } catch (e) {}
      return;
    }
    if (form.querySelector('input[name="csrf"]')) return;
    var input = document.createElement('input');
    input.type = 'hidden';
    input.name = 'csrf';
    input.value = token;
    form.appendChild(input);
  }
  document.addEventListener('submit', function (event) { add(event.target); }, true);
  document.querySelectorAll('form').forEach(add);
  document.querySelectorAll('a[href*="/logout"]').forEach(function (link) {
    try {
      var url = new URL(link.href, location.origin);
      url.searchParams.set('csrf', token);
      link.href = url.toString();
    } catch (e) {}
  });
  function risky(method) {
    method = (method || 'GET').toUpperCase();
    return method !== 'GET' && method !== 'HEAD';
  }
  if (window.fetch) {
    var originalFetch = window.fetch;
    window.fetch = function (input, init) {
      init = init || {};
      var method = init.method || (input && input.method) || 'GET';
      if (risky(method)) {
        try {
          var headers = new Headers(init.headers || (input && input.headers) || undefined);
          headers.set('X-CSRF-Token', token);
          init = Object.assign({}, init, { headers: headers });
          if (input && input.method && !init.method) init.method = input.method;
        } catch (e) {}
      }
      return originalFetch.call(this, input, init);
    };
  }
  var originalOpen = XMLHttpRequest.prototype.open;
  var originalSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (method) {
    this.__csrfMethod = method;
    return originalOpen.apply(this, arguments);
  };
  XMLHttpRequest.prototype.send = function () {
    if (risky(this.__csrfMethod)) {
      try { this.setRequestHeader('X-CSRF-Token', token); } catch (e) {}
    }
    return originalSend.apply(this, arguments);
  };
})();
</script>
"""


HEAD_END = "</head>"
BODY_END = "</body>"


def _inject_admin_token(document: str, token: str) -> str:
    meta = f'<meta name="admin-csrf-token" content="{html_module.escape(token, quote=True)}">'
    if HEAD_END in document:
        document = document.replace(HEAD_END, meta + HEAD_END, 1)
    else:
        document = meta + document
    if BODY_END in document:
        document = document.replace(BODY_END, ADMIN_SCRIPT + BODY_END, 1)
    else:
        document += ADMIN_SCRIPT
    return document
