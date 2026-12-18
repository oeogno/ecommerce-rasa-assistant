"""FastAPI Web BFF: serves the chat UI and proxies Rasa REST."""

from __future__ import annotations

import logging
import mimetypes
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Iterable

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .clients import (
    AIServiceClient,
    RasaClient,
    RasaClientError,
    RasaConnectionError,
    RasaResponseError,
    RasaStatusError,
    RasaTimeoutError,
)
from .schemas import BotMessage, ChatRequest, ChatResponse, HealthResponse, QuickReply
from .settings import WebSettings

# Windows may associate .js with text/plain in the registry. Browsers enforce
# strict MIME checks for scripts when X-Content-Type-Options: nosniff is set.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("text/css", ".css")

logger = logging.getLogger(__name__)


def _clean_image(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    if value.startswith("//") or not value.startswith(
        ("http://", "https://", "/")
    ):
        return None
    return value


def _normalize_messages(raw: Iterable[dict[str, Any]]) -> list[BotMessage]:
    """Convert Rasa REST payloads into the stable shape used by the UI."""

    messages: list[BotMessage] = []
    for item in raw:
        text = str(item.get("text") or "").strip()
        buttons: list[QuickReply] = []
        seen: set[tuple[str, str]] = set()
        for button in item.get("buttons") or []:
            if not isinstance(button, dict):
                continue
            title = str(button.get("title") or "").strip()
            payload = button.get("payload")
            payload_text = payload.strip() if isinstance(payload, str) else ""
            payload_text = payload_text or title
            if not title or not payload_text:
                continue
            key = (title, payload_text)
            if key in seen:
                continue
            seen.add(key)
            buttons.append(QuickReply(title=title, payload=payload_text))

        image = _clean_image(item.get("image"))
        if text or buttons or image:
            messages.append(BotMessage(text=text, buttons=buttons, image=image))
    return messages


def create_app(
    rasa_client: Any | None = None,
    ai_client: Any | None = None,
    settings: WebSettings | None = None,
    static_dir: Path | str | None = None,
) -> FastAPI:
    """Create the BFF; upstream clients can be injected in tests."""

    config = settings or WebSettings.from_env()
    static_path = Path(static_dir or config.static_dir)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.rasa = rasa_client or RasaClient(
            config.rasa_url,
            timeout=config.request_timeout,
            connect_timeout=config.connect_timeout,
        )
        app.state.ai = ai_client or AIServiceClient(
            config.ai_service_url,
            token=config.internal_token,
            connect_timeout=config.connect_timeout,
        )
        try:
            yield
        finally:
            for name in ("rasa", "ai"):
                upstream = getattr(app.state, name, None)
                close = getattr(upstream, "close", None)
                if callable(close):
                    close()

    app = FastAPI(
        title="E-commerce Web BFF",
        description="Browser-facing chat gateway for the Rasa assistant.",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.settings = config
    app.state.rasa = rasa_client
    app.state.ai = ai_client

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next: Any) -> Any:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        # Always revalidate so updated static assets are picked up immediately.
        response.headers.setdefault("Cache-Control", "no-cache")
        return response

    def _health(request: Request) -> HealthResponse:
        rasa = getattr(request.app.state, "rasa", None)
        ai = getattr(request.app.state, "ai", None)

        try:
            rasa_ok = bool(rasa and rasa.health())
        except Exception:  # noqa: BLE001
            logger.exception("Rasa health check failed")
            rasa_ok = False

        try:
            ai_ok = bool(ai and ai.health())
        except Exception:  # noqa: BLE001
            logger.exception("AI Service health check failed")
            ai_ok = False

        return HealthResponse(
            status="ok" if rasa_ok and ai_ok else "degraded",
            rasa="ok" if rasa_ok else "error",
            ai_service="ok" if ai_ok else "error",
        )

    @app.get("/health", response_model=HealthResponse, tags=["system"])
    @app.get(
        "/api/health",
        response_model=HealthResponse,
        include_in_schema=False,
    )
    def health(request: Request) -> HealthResponse:
        return _health(request)

    @app.post("/api/chat", response_model=ChatResponse, tags=["chat"])
    def chat(payload: ChatRequest, request: Request) -> ChatResponse:
        started = time.perf_counter()
        try:
            raw_messages = request.app.state.rasa.send_message(
                payload.session_id, payload.message
            )
        except RasaTimeoutError as exc:
            logger.warning("Rasa timed out for session %s", payload.session_id)
            raise HTTPException(
                status_code=504, detail="客服服务响应超时，请稍后重试。"
            ) from exc
        except RasaConnectionError as exc:
            logger.warning("Rasa is unreachable for session %s", payload.session_id)
            raise HTTPException(
                status_code=503, detail="客服服务暂时不可用，请稍后重试。"
            ) from exc
        except RasaStatusError as exc:
            logger.warning(
                "Rasa returned HTTP %s for session %s",
                exc.status_code,
                payload.session_id,
            )
            raise HTTPException(
                status_code=502, detail="客服服务返回异常，请稍后重试。"
            ) from exc
        except RasaResponseError as exc:
            logger.warning(
                "Rasa returned an invalid response for session %s",
                payload.session_id,
            )
            raise HTTPException(
                status_code=502, detail="客服服务返回异常，请稍后重试。"
            ) from exc
        except RasaClientError as exc:
            logger.warning("Rasa request failed: %s", exc)
            raise HTTPException(
                status_code=502, detail="客服服务调用失败，请稍后重试。"
            ) from exc
        except Exception as exc:  # noqa: BLE001
            logger.exception("Unexpected Rasa error for session %s", payload.session_id)
            raise HTTPException(
                status_code=502, detail="客服服务调用失败，请稍后重试。"
            ) from exc

        messages = _normalize_messages(raw_messages)
        if not messages:
            messages = [
                BotMessage(
                    text=(
                        "抱歉，我暂时没有理解你的问题。"
                        "可以换一种说法，或提供订单号再试。"
                    )
                )
            ]

        took_ms = int(round((time.perf_counter() - started) * 1000))
        logger.info(
            "chat session=%s chars=%d replies=%d took_ms=%d",
            payload.session_id,
            len(payload.message),
            len(messages),
            took_ms,
        )
        return ChatResponse(
            session_id=payload.session_id,
            messages=messages,
            took_ms=took_ms,
        )

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(static_path / "index.html")

    app.mount("/static", StaticFiles(directory=static_path), name="static")
    return app


app = create_app()
