"""The outbound HTTP client can enforce the SSRF guard on initial requests and redirects."""

from __future__ import annotations

import httpx
import pytest

from imovel.http import HttpClient
from imovel.netguard import OutboundURLRejected


def test_guarded_client_rejects_a_private_initial_url(settings):
    def handler(request):
        pytest.fail(f"unexpected request to {request.url}")

    with HttpClient(
        settings,
        transport=httpx.MockTransport(handler),
        validate_outbound=True,
    ) as client:
        with pytest.raises(OutboundURLRejected):
            client.get("http://127.0.0.1:8000/admin")


def test_guarded_client_rejects_a_redirect_to_a_private_address(settings):
    calls: list[str] = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(302, headers={"Location": "http://127.0.0.1:9101/secret"})

    with HttpClient(
        settings,
        transport=httpx.MockTransport(handler),
        validate_outbound=True,
    ) as client:
        with pytest.raises(OutboundURLRejected):
            client.get("https://public.example/listing")

    # The redirect target was never requested.
    assert calls == ["https://public.example/listing"]


def test_status_returns_the_final_code(settings):
    calls: list[str] = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(404, content=b"missing")

    with HttpClient(settings, transport=httpx.MockTransport(handler)) as client:
        assert client.status("https://public.example/listing") == 404
    assert calls == ["https://public.example/listing"]
