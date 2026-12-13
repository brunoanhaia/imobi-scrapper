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
