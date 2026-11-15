"""API tests for the Web BFF using injected upstream fakes."""

from __future__ import annotations

from html.parser import HTMLParser
from typing import Any

from fastapi.testclient import TestClient

from services.web_bff.app import create_app
from services.web_bff.clients import (
    RasaConnectionError,
    RasaResponseError,
    RasaStatusError,
    RasaTimeoutError,
)
from services.web_bff.settings import WebSettings

SESSION = "test-session-1"


class _FakeRasa:
    def __init__(
        self,
        payload: list[dict[str, Any]] | None = None,
        *,
        error: Exception | None = None,
        healthy: bool = True,
    ) -> None:
        self.payload = payload if payload is not None else []
        self.error = error
        self.healthy = healthy
        self.calls: list[tuple[str, str]] = []
        self.closed = False

    def send_message(self, session_id: str, message: str) -> list[dict[str, Any]]:
        self.calls.append((session_id, message))
        if self.error is not None:
            raise self.error
        return self.payload

    def health(self) -> bool:
        return self.healthy

    def close(self) -> None:
        self.closed = True


class _FakeAI:
    def __init__(self, healthy: bool = True, *, error: Exception | None = None) -> None:
        self.healthy = healthy
        self.error = error
        self.closed = False

    def health(self) -> bool:
        if self.error is not None:
            raise self.error
        return self.healthy

    def close(self) -> None:
        self.closed = True


def _settings() -> WebSettings:
    return WebSettings(
        host="127.0.0.1",
        port=8080,
        rasa_url="http://rasa.test",
        ai_service_url="http://ai.test",
        internal_token="test-token",
        request_timeout=5.0,
        connect_timeout=1.0,
    )


def _client(
    rasa: _FakeRasa | None = None,
    ai: _FakeAI | None = None,
) -> TestClient:
    return TestClient(
        create_app(
            rasa_client=rasa or _FakeRasa(),
            ai_client=ai or _FakeAI(),
            settings=_settings(),
        )
    )


class _TypingParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.typing_hidden = False
        self.saw_typing = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if attributes.get("id") == "typing":
            self.saw_typing = True
            self.typing_hidden = "hidden" in attributes


def test_index_and_static_assets_are_served() -> None:
    with _client() as client:
        index = client.get("/")
        styles = client.get("/static/styles.css")
        script = client.get("/static/app.js")

    assert index.status_code == 200
    assert "电商智能客服" in index.text
    assert "/static/app.js" in index.text
    assert styles.status_code == 200
    assert script.status_code == 200
    assert styles.headers["content-type"].startswith("text/css")
    assert script.headers["content-type"].startswith("text/javascript")


def test_typing_indicator_starts_hidden() -> None:
    with _client() as client:
        html = client.get("/").text

    parser = _TypingParser()
    parser.feed(html)
    assert parser.saw_typing is True
    assert parser.typing_hidden is True


def test_health_reports_all_upstreams_ok() -> None:
    with _client() as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "web-bff",
        "rasa": "ok",
        "ai_service": "ok",
    }


def test_health_degrades_when_ai_service_is_down() -> None:
    with _client(ai=_FakeAI(healthy=False)) as client:
        response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "degraded"
    assert body["rasa"] == "ok"
    assert body["ai_service"] == "error"


def test_chat_proxies_message_and_normalizes_buttons() -> None:
    rasa = _FakeRasa(
        [
            {"text": "可以在订单详情页申请电子发票。"},
            {
                "text": "还需要其他帮助吗？",
                "buttons": [
                    {"title": "查询订单", "payload": "查询订单 1234567890"},
                    {"title": "查询订单", "payload": "查询订单 1234567890"},
                ],
                "image": "https://example.com/invoice.png",
            },
        ]
    )
    with _client(rasa=rasa) as client:
        response = client.post(
            "/api/chat",
            json={"session_id": SESSION, "message": "  发票怎么开？  "},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["session_id"] == SESSION
    assert body["messages"][0]["text"] == "可以在订单详情页申请电子发票。"
    assert body["messages"][1]["buttons"] == [
        {"title": "查询订单", "payload": "查询订单 1234567890"}
    ]
    assert body["messages"][1]["image"] == "https://example.com/invoice.png"
    assert isinstance(body["took_ms"], int)
    assert rasa.calls == [(SESSION, "发票怎么开？")]


def test_chat_filters_unsafe_image_urls() -> None:
    rasa = _FakeRasa([{"text": "请看图片", "image": "javascript:alert(1)"}])
    with _client(rasa=rasa) as client:
        response = client.post(
            "/api/chat",
            json={"session_id": SESSION, "message": "发货了吗"},
        )

    assert response.status_code == 200
    assert response.json()["messages"][0]["image"] is None


def test_chat_returns_friendly_message_for_empty_rasa_payload() -> None:
    with _client(rasa=_FakeRasa([])) as client:
        response = client.post(
            "/api/chat",
            json={"session_id": SESSION, "message": "你好"},
        )

    assert response.status_code == 200
    messages = response.json()["messages"]
    assert len(messages) == 1
    assert "没有理解" in messages[0]["text"]


def test_chat_rejects_blank_message() -> None:
    with _client() as client:
        response = client.post(
            "/api/chat",
            json={"session_id": SESSION, "message": "   "},
        )

    assert response.status_code == 422


def test_chat_rejects_invalid_session_id() -> None:
    with _client() as client:
        response = client.post(
            "/api/chat",
            json={"session_id": "bad session!", "message": "你好"},
        )

    assert response.status_code == 422


def test_chat_maps_rasa_timeout_to_gateway_timeout() -> None:
    with _client(rasa=_FakeRasa(error=RasaTimeoutError("timeout"))) as client:
        response = client.post(
            "/api/chat",
            json={"session_id": SESSION, "message": "你好"},
        )

    assert response.status_code == 504
    assert "超时" in response.json()["detail"]


def test_chat_maps_rasa_connection_error_to_service_unavailable() -> None:
    with _client(
        rasa=_FakeRasa(error=RasaConnectionError("connection refused"))
    ) as client:
        response = client.post(
            "/api/chat",
            json={"session_id": SESSION, "message": "你好"},
        )

    assert response.status_code == 503
    assert "暂时不可用" in response.json()["detail"]


def test_chat_maps_rasa_status_error_to_bad_gateway() -> None:
    with _client(
        rasa=_FakeRasa(error=RasaStatusError("server error", status_code=500))
    ) as client:
        response = client.post(
            "/api/chat",
            json={"session_id": SESSION, "message": "你好"},
        )

    assert response.status_code == 502
    assert "返回异常" in response.json()["detail"]


def test_chat_maps_invalid_rasa_payload_to_bad_gateway() -> None:
    with _client(rasa=_FakeRasa(error=RasaResponseError("bad json"))) as client:
        response = client.post(
            "/api/chat",
            json={"session_id": SESSION, "message": "你好"},
        )

    assert response.status_code == 502
