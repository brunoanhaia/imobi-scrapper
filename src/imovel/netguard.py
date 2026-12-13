"""Outbound URL policy for fetches driven by scraped data (SSRF guard)."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit

DEFAULT_PORTS = {"http": 80, "https": 443}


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


def validate_outbound_url(url: str) -> str:
    """Reject URLs that would make the server fetch a private or reserved address.

    The check is applied before every request driven by a listing URL. It also runs on each
    redirect hop when the HTTP client is created through :func:`guarded_event_hooks`.
    """
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in DEFAULT_PORTS:
        raise OutboundURLRejected(f"unsupported URL scheme: {scheme or '(empty)'}")
    if parts.username is not None or parts.password is not None:
        raise OutboundURLRejected("URLs with userinfo are not allowed")
    host = parts.hostname
    if not host:
        raise OutboundURLRejected("URL has no host")
    try:
        port = parts.port or DEFAULT_PORTS[scheme]
    except ValueError as error:
        raise OutboundURLRejected("URL has an invalid port") from error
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
    return url


def guarded_event_hooks() -> dict[str, list]:
    """Return ``httpx`` event hooks that validate the initial request and every redirect."""
    import httpx

    def validate_request(request: httpx.Request) -> None:
        validate_outbound_url(str(request.url))

    return {"request": [validate_request]}
