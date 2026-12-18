"""FastAPI AI Service for GraphRAG retrieval and grounded answers."""

from __future__ import annotations

import hmac
import logging
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import Depends, FastAPI, Header, HTTPException, Request

from services.graphrag.generative import GenerativeGraphRAGRetriever
from services.graphrag.retriever import GraphRAGResult, GraphRAGRetriever
from services.graphrag.store import Neo4jStore

from .answers import fallback_answer
from .llm import CHITCHAT_SYSTEM_PROMPT, LLMError, OpenAICompatibleLLM, build_user_prompt
from .schemas import (
    AnswerRequest,
    AnswerResponse,
    ChitChatRequest,
    ChitChatResponse,
    Citation,
    HealthResponse,
    RetrieveRequest,
    RetrieveResponse,
)
from .settings import AIServiceSettings

logger = logging.getLogger(__name__)


def _require_internal_token(
    request: Request,
    x_internal_token: str | None = Header(default=None, alias="X-Internal-Token"),
) -> None:
    expected = getattr(request.app.state.settings, "internal_token", "")
    if expected and not hmac.compare_digest(expected, x_internal_token or ""):
        raise HTTPException(status_code=401, detail="Invalid internal token")


def _get_retriever(request: Request) -> Any:
    retriever = getattr(request.app.state, "retriever", None)
    if retriever is None:
        raise HTTPException(status_code=503, detail="GraphRAG retriever is not ready")
    return retriever


def _run_retrieval(request: Request, payload: RetrieveRequest) -> GraphRAGResult:
    retriever = _get_retriever(request)
    try:
        return retriever.retrieve(
            payload.query, top_k=payload.top_k, expand=payload.expand
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("GraphRAG retrieval failed for query %r", payload.query)
        raise HTTPException(
            status_code=503, detail="GraphRAG retrieval is unavailable"
        ) from exc


def create_app(
    retriever: Any | None = None,
    llm: Any | None = None,
    settings: AIServiceSettings | None = None,
) -> FastAPI:
    """Create the app; dependencies can be injected in tests."""

    config = settings or AIServiceSettings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        store: Neo4jStore | None = None
        app.state.llm = llm or OpenAICompatibleLLM(config.llm)
        if retriever is None:
            store = Neo4jStore(config.graph)
            app.state.store = store
            fallback = GraphRAGRetriever(store, config.graph)
            app.state.retriever = GenerativeGraphRAGRetriever(fallback, app.state.llm)
        else:
            app.state.retriever = retriever
            app.state.store = getattr(retriever, "store", None)
        try:
            yield
        finally:
            if hasattr(app.state.llm, "close"):
                app.state.llm.close()
            if store is not None:
                store.close()

    app = FastAPI(
        title="E-commerce AI Service",
        description="GraphRAG retrieval and grounded knowledge answers.",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.settings = config
    app.state.retriever = retriever
    app.state.llm = llm
    app.state.store = None

    @app.get("/health", response_model=HealthResponse)
    def health(request: Request) -> HealthResponse:
        store = getattr(request.app.state, "store", None)
        neo4j = "skipped"
        status = "ok"
        if store is not None:
            try:
                store.run("RETURN 1 AS ok")
                neo4j = "ok"
            except Exception:  # noqa: BLE001
                logger.exception("Neo4j health check failed")
                neo4j = "error"
                status = "degraded"
        llm_client = getattr(request.app.state, "llm", None)
        return HealthResponse(
            status=status,
            neo4j=neo4j,
            llm_configured=bool(getattr(llm_client, "configured", False)),
        )

    @app.post(
        "/retrieve",
        response_model=RetrieveResponse,
        dependencies=[Depends(_require_internal_token)],
    )
    def retrieve(payload: RetrieveRequest, request: Request) -> RetrieveResponse:
        return RetrieveResponse.from_result(_run_retrieval(request, payload))

    @app.post(
        "/answer",
        response_model=AnswerResponse,
        dependencies=[Depends(_require_internal_token)],
    )
    def answer(payload: AnswerRequest, request: Request) -> AnswerResponse:
        result = _run_retrieval(request, payload)
        llm_client = getattr(request.app.state, "llm", None)
        mode = "fallback"
        answer_text = fallback_answer(result)
        if bool(getattr(llm_client, "configured", False)):
            try:
                answer_text = llm_client.complete(
                    build_user_prompt(payload.query, result.context)
                )
                mode = "llm"
            except LLMError:
                logger.warning("LLM answer failed; returning extractive fallback")
            except Exception:  # noqa: BLE001
                logger.exception("Unexpected LLM error; returning extractive fallback")

        citations = [
            Citation(
                chunk_id=chunk.chunk_id,
                title=chunk.title,
                heading=chunk.heading,
                score=round(chunk.score, 4),
            )
            for chunk in result.chunks[:3]
        ]
        return AnswerResponse(
            query=result.query,
            answer=answer_text,
            mode=mode,
            citations=citations,
            entities=result.entities,
            facts=result.facts,
            context=result.context if payload.include_context else None,
        )

    @app.post(
        "/chat",
        response_model=ChitChatResponse,
        dependencies=[Depends(_require_internal_token)],
    )
    def chitchat(payload: ChitChatRequest, request: Request) -> ChitChatResponse:
        llm_client = getattr(request.app.state, "llm", None)
        if bool(getattr(llm_client, "configured", False)):
            try:
                answer_text = llm_client.complete(
                    f"用户说：{payload.message}",
                    system_prompt=CHITCHAT_SYSTEM_PROMPT,
                    max_tokens=240,
                )
                return ChitChatResponse(answer=answer_text, mode="llm")
            except LLMError:
                logger.warning("LLM chitchat failed; returning safe fallback")
            except Exception:  # noqa: BLE001
                logger.exception("Unexpected chitchat error; returning safe fallback")
        return ChitChatResponse(
            answer="我在呢。你可以随便聊聊，也可以让我帮你查订单、物流或商品政策。",
            mode="fallback",
        )

    return app


app = create_app()
