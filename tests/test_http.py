"""The outbound HTTP client can enforce the SSRF guard on initial requests and redirects."""

from __future__ import annotations

import httpx
import pytest

from imovel.http import HttpClient, HttpError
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


def test_response_size_is_capped(settings):
    def handler(request):
        return httpx.Response(200, content=b"x" * 2048)

    capped = settings.model_copy(update={"max_response_bytes": 1024})
    with HttpClient(capped, transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(HttpError):
            client.get("https://public.example/listing")


def test_streamed_response_keeps_text_and_url(settings):
    def handler(request):
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            content=b"<h1>ok</h1>",
        )

    with HttpClient(settings, transport=httpx.MockTransport(handler)) as client:
        response = client.get("https://public.example/listing")

    assert response.text == "<h1>ok</h1>"
    assert str(response.url) == "https://public.example/listing"
