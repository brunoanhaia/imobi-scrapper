"""Outbound URL policy for fetches driven by scraped data (SSRF guard)."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit

import httpcore2
import httpx2

DEFAULT_PORTS = {"http": 80, "https": 443}
ALLOWED_PORTS = frozenset(DEFAULT_PORTS.values())


class OutboundURLRejected(ValueError):
    """The URL is not safe to fetch from the server (scheme, host or resolved address)."""


def resolve_host(host: str, port: int) -> list[str]:
    """Resolve ``host`` to every address, keeping the function easy to stub in tests."""
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [info[4][0] for info in infos]


def _is_public(address: str) -> bool:
    try:
        # IPv6 scoped addresses carry a zone suffix (``fe80::1%eth0``).
        return ipaddress.ip_address(address.split("%", 1)[0]).is_global
    except ValueError:
        return False


def resolve_outbound_addresses(host: str, port: int) -> list[str]:
    """Resolve a host to every public address, rejecting any private answer.

    Returning the addresses (instead of only validating the name) lets the transport connect
    to exactly what was checked, so a second DNS answer cannot redirect the connection.
    """
    try:
        # Literal addresses need no DNS lookup and must be checked even when tests stub the
        # resolver.
        literal = str(ipaddress.ip_address(host))
    except ValueError:
        try:
            addresses = resolve_host(host, port)
        except OSError as error:
            raise OutboundURLRejected(f"could not resolve {host}") from error
    else:
        addresses = [literal]
    if not addresses:
        raise OutboundURLRejected(f"{host} did not resolve")
    if not all(_is_public(address) for address in addresses):
        raise OutboundURLRejected(f"{host} resolves to a non-public address")
    return addresses


def resolve_outbound_address(host: str, port: int) -> str:
    """Return one public address; kept for callers that only need a validation probe."""
    return resolve_outbound_addresses(host, port)[0]


def _outbound_port(url_parts, scheme: str, allowed_ports: frozenset[int] | None) -> int:
    """Return the validated port for ``url_parts`` or reject it."""
    try:
        explicit_port = url_parts.port
    except ValueError as error:
        raise OutboundURLRejected("URL has an invalid port") from error
    port = DEFAULT_PORTS[scheme] if explicit_port is None else explicit_port
    permitted = ALLOWED_PORTS if allowed_ports is None else allowed_ports
    if port not in permitted:
        raise OutboundURLRejected(f"port {port} is not allowed for outbound requests")
    return port


def validate_outbound_url(
    url: str, allowed_ports: frozenset[int] | None = None
) -> str:
    """Reject URLs that would make the server fetch a private or reserved address.

    The check is applied before every request driven by a listing URL. It also runs on each
    redirect hop when the HTTP client is created through :func:`guarded_event_hooks`.
    By default only ports 80 and 443 are allowed; pass ``allowed_ports`` to add an exception.
    """
    try:
        parts = urlsplit(url)
    except ValueError as error:
        # ``urlsplit`` raises on malformed scraped values such as ``https://[``.
        raise OutboundURLRejected("URL could not be parsed") from error
    scheme = parts.scheme.lower()
    if scheme not in DEFAULT_PORTS:
        raise OutboundURLRejected(f"unsupported URL scheme: {scheme or '(empty)'}")
    if parts.username is not None or parts.password is not None:
        raise OutboundURLRejected("URLs with userinfo are not allowed")
    host = parts.hostname
    if not host:
        raise OutboundURLRejected("URL has no host")
    port = _outbound_port(parts, scheme, allowed_ports)
    resolve_outbound_address(host, port)
    return url


def guarded_event_hooks() -> dict[str, list]:
    """Return ``httpx2`` event hooks that validate the initial request and every redirect."""

    def validate_request(request: httpx2.Request) -> None:
        validate_outbound_url(str(request.url))

    return {"request": [validate_request]}


class PinnedSyncBackend(httpcore2.SyncBackend):
    """Connect to the checked IP instead of resolving the hostname a second time."""

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: list[tuple[int, int, int]] | None = None,
    ) -> httpcore2.NetworkStream:
        try:
            addresses = resolve_outbound_addresses(host, port)
        except OutboundURLRejected as error:
            raise httpcore2.ConnectError(str(error)) from error
        last_error: Exception | None = None
        for address in addresses:
            try:
                return super().connect_tcp(address, port, timeout, local_address, socket_options)
            except (httpcore2.ConnectError, OSError) as error:
                # A record may be unreachable even when its sibling is fine; keep trying the
                # validated addresses instead of failing the whole fetch.
                last_error = error
        raise httpcore2.ConnectError(f"could not connect to {host}") from last_error


class PinnedTransport(httpx2.HTTPTransport):
    """An ``httpx2`` transport whose TCP connections are pinned to validated public IPs.

    TLS still uses the original hostname for SNI and certificate verification because
    httpcore2 keeps the origin host for ``server_hostname``.
    """

    def __init__(self, **kwargs: object) -> None:
        """Let httpx2 build its pool, then rebuild it with the pinned network backend."""
        super().__init__(**kwargs)
        pool = self._pool  # pylint: disable=access-member-before-definition
        if not isinstance(pool, httpcore2.ConnectionPool) or pool._proxy is not None:
            raise RuntimeError("PinnedTransport does not support proxies")
        self._pool = httpcore2.ConnectionPool(
            ssl_context=pool._ssl_context,
            max_connections=pool._max_connections,
            max_keepalive_connections=pool._max_keepalive_connections,
            keepalive_expiry=pool._keepalive_expiry,
            http1=pool._http1,
            http2=pool._http2,
            retries=pool._retries,
            local_address=pool._local_address,
            uds=pool._uds,
            network_backend=PinnedSyncBackend(),
            socket_options=pool._socket_options,
        )
