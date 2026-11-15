"""Unit tests for the Web BFF HTTP clients using httpx mock transport."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from services.web_bff.clients import (
    AIServiceClient,
    RasaClient,
    RasaResponseError,
    RasaStatusError,
)


def _http_client(handler: Any) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_rasa_client_sends_sender_and_message() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert str(request.url) == "http://rasa.test/webhooks/rest/webhook"
        assert json.loads(request.content) == {
            "sender": "session-1",
            "message": "你好",
        }
        return httpx.Response(200, json=[{"text": "你好，有什么可以帮你？"}])

    with _http_client(handler) as http:
        rasa = RasaClient("http://rasa.test", client=http)
        payload = rasa.send_message("session-1", "你好")

    assert payload == [{"text": "你好，有什么可以帮你？"}]


def test_rasa_client_maps_http_error_to_status_error() -> None:
    with _http_client(lambda request: httpx.Response(500, text="boom")) as http:
        rasa = RasaClient("http://rasa.test", client=http)
        with pytest.raises(RasaStatusError) as exc_info:
            rasa.send_message("session-1", "你好")

    assert exc_info.value.status_code == 500


def test_rasa_client_rejects_non_list_payload() -> None:
    with _http_client(lambda request: httpx.Response(200, json={"text": "x"})) as http:
        rasa = RasaClient("http://rasa.test", client=http)
        with pytest.raises(RasaResponseError):
            rasa.send_message("session-1", "你好")


def test_ai_service_client_sends_token_and_reads_ok_status() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "http://ai.test/health"
        assert request.headers["X-Internal-Token"] == "secret"
        return httpx.Response(200, json={"status": "ok"})

    with _http_client(handler) as http:
        ai = AIServiceClient("http://ai.test", token="secret", client=http)
        assert ai.health() is True


def test_ai_service_client_reports_degraded_or_http_error_as_false() -> None:
    with _http_client(
        lambda request: httpx.Response(200, json={"status": "degraded"})
    ) as http:
        ai = AIServiceClient("http://ai.test", client=http)
        assert ai.health() is False

    with _http_client(lambda request: httpx.Response(500)) as http:
        ai = AIServiceClient("http://ai.test", client=http)
        assert ai.health() is False


def test_rasa_client_health_requires_success_status() -> None:
    with _http_client(lambda request: httpx.Response(200, text="ok")) as http:
        rasa = RasaClient("http://rasa.test", client=http)
        assert rasa.health() is True

    with _http_client(lambda request: httpx.Response(404)) as http:
        rasa = RasaClient("http://rasa.test", client=http)
        assert rasa.health() is False
