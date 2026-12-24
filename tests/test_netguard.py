"""Outbound URL policy: listing fetches must never reach private infrastructure."""

from __future__ import annotations

import socket

import pytest

from imovel.netguard import OutboundURLRejected, validate_outbound_url


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://127.0.0.1:8000/admin",
        "http://10.0.0.5/",
        "http://172.16.0.1/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://[fd00::1]/",
    ],
)
def test_rejects_private_and_loopback_literals(url):
    with pytest.raises(OutboundURLRejected):
        validate_outbound_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/x",
        "file:///etc/passwd",
        "https://user:pass@example.com/",
        "https:///no-host",
        "http://example.com:bad/",
    ],
)
def test_rejects_unsafe_shapes(url):
    with pytest.raises(OutboundURLRejected):
        validate_outbound_url(url)


def test_rejects_a_url_that_cannot_be_parsed():
    """Malformed scraped values must become OutboundURLRejected, not a bare ValueError."""
    with pytest.raises(OutboundURLRejected):
        validate_outbound_url("https://[")


def test_rejects_a_hostname_that_resolves_to_a_private_address(monkeypatch):
    monkeypatch.setattr("imovel.netguard.resolve_host", lambda host, port: ["10.1.2.3"])
    with pytest.raises(OutboundURLRejected):
        validate_outbound_url("https://portal.example.com/imovel/1")


def test_rejects_an_unresolvable_host(monkeypatch):
    def fail(host, port):
        raise socket.gaierror("no such host")

    monkeypatch.setattr("imovel.netguard.resolve_host", fail)
    with pytest.raises(OutboundURLRejected):
        validate_outbound_url("https://missing.example.com/imovel/1")


def test_accepts_a_public_host():
    assert validate_outbound_url("https://portal.example.com/imovel/1") == (
        "https://portal.example.com/imovel/1"
    )


def test_resolve_outbound_address_returns_one_public_ip(monkeypatch):
    from imovel.netguard import resolve_outbound_address

    monkeypatch.setattr("imovel.netguard.resolve_host", lambda host, port: ["93.184.216.34"])
    assert resolve_outbound_address("portal.example.com", 443) == "93.184.216.34"


def test_resolve_outbound_address_rejects_private(monkeypatch):
    from imovel.netguard import resolve_outbound_address

    monkeypatch.setattr("imovel.netguard.resolve_host", lambda host, port: ["10.0.0.5"])
    with pytest.raises(OutboundURLRejected):
        resolve_outbound_address("portal.example.com", 443)


def test_pinned_backend_uses_the_resolved_ip(monkeypatch):
    import httpcore2

    from imovel.netguard import PinnedSyncBackend

    seen: dict[str, str] = {}
    monkeypatch.setattr("imovel.netguard.resolve_host", lambda host, port: ["93.184.216.34"])

    def fake_connect(self, host, port, timeout=None, local_address=None, socket_options=None):
        seen["host"] = host
        return object()

    monkeypatch.setattr(httpcore2.SyncBackend, "connect_tcp", fake_connect)
    PinnedSyncBackend().connect_tcp("portal.example.com", 443)

    assert seen["host"] == "93.184.216.34"


def test_pinned_transport_rebuilds_its_pool_with_the_guarded_backend():
    """The httpx2/httpcore2 internals we rebuild must expose the pinned network backend."""
    import httpcore2

    from imovel.netguard import PinnedSyncBackend, PinnedTransport

    transport = PinnedTransport()
    try:
        assert isinstance(transport._pool, httpcore2.ConnectionPool)
        assert isinstance(transport._pool._network_backend, PinnedSyncBackend)
    finally:
        transport.close()


def test_pinned_backend_falls_back_to_a_working_address(monkeypatch):
    import httpcore2

    from imovel.netguard import PinnedSyncBackend

    monkeypatch.setattr(
        "imovel.netguard.resolve_host",
        lambda host, port: ["93.184.216.34", "93.184.216.35"],
    )
    calls: list[str] = []

    def fake_connect(self, host, port, timeout=None, local_address=None, socket_options=None):
        calls.append(host)
        if host == "93.184.216.34":
            raise httpcore2.ConnectError("unreachable")
        return object()

    monkeypatch.setattr(httpcore2.SyncBackend, "connect_tcp", fake_connect)
    PinnedSyncBackend().connect_tcp("portal.example.com", 443)

    assert calls == ["93.184.216.34", "93.184.216.35"]


def test_pinned_backend_rejects_private_answers(monkeypatch):
    import httpcore2

    from imovel.netguard import PinnedSyncBackend

    monkeypatch.setattr("imovel.netguard.resolve_host", lambda host, port: ["10.0.0.5"])
    with pytest.raises(httpcore2.ConnectError):
        PinnedSyncBackend().connect_tcp("portal.example.com", 443)


def test_rejects_an_explicit_port_zero():
    """An explicit ``:0`` must not fall back to the scheme default port."""
    with pytest.raises(OutboundURLRejected):
        validate_outbound_url("https://example.com:0/admin")


def test_rejects_non_standard_ports_with_an_explicit_exception():
    """Only 80/443 are reachable by default; callers can pass an explicit exception."""
    with pytest.raises(OutboundURLRejected):
        validate_outbound_url("https://example.com:8443/admin")
    with pytest.raises(OutboundURLRejected):
        validate_outbound_url("http://example.com:8080/admin")
    allowed = validate_outbound_url(
        "https://example.com:8443/admin", allowed_ports=frozenset({443, 8443})
    )
    assert allowed == "https://example.com:8443/admin"
