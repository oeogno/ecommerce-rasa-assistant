"""API tests for the FastAPI AI Service using injected fakes."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from services.ai_service.app import create_app
from services.ai_service.llm import LLMError
from services.ai_service.settings import AIServiceSettings, LLMSettings
from services.graphrag.retriever import GraphRAGResult, RetrievedChunk
from services.graphrag.settings import Settings

TOKEN = "test-internal-token"


class _FakeStore:
    def run(self, cypher: str, **parameters: Any) -> list[dict[str, Any]]:
        return [{"ok": 1}]


class _FakeRetriever:
    def __init__(self) -> None:
        self.store = _FakeStore()

    def retrieve(
        self, query: str, top_k: int = 5, expand: bool = True
    ) -> GraphRAGResult:
        chunk = RetrievedChunk(
            chunk_id="return_policy#000",
            document_id="return_policy",
            policy_id="return_policy",
            title="退换货政策",
            heading="七天无理由退货",
            text="消费者自签收之日起 7 天内，商品完好可以申请无理由退货。",
            chunk_index=0,
            score=0.91,
            vector_score=0.88,
            lexical_score=0.76,
            entity_boost=0.0,
            source="vector+fulltext",
        )
        return GraphRAGResult(
            query=query,
            entities={"order_no": [], "products": [], "categories": []},
            chunks=[chunk],
            facts={},
            context=(
                "### 知识库片段\n"
                "[1] 退换货政策 / 七天无理由退货 (score=0.910, source=vector+fulltext)\n"
                "消费者自签收之日起 7 天内，商品完好可以申请无理由退货。"
            ),
        )


class _FakeLLM:
    def __init__(self, configured: bool = True, fail: bool = False) -> None:
        self.configured = configured
        self.fail = fail
        self.closed = False

    def complete(self, user_prompt: str, **kwargs: Any) -> str:
        if self.fail:
            raise LLMError("simulated failure")
        if "检索上下文" in user_prompt:
            assert "七天无理由退货" in user_prompt
            return "签收后 7 天内且商品完好，可以申请无理由退货。[1]"
        return "很高兴听到这个，我在这里陪你聊。"

    def close(self) -> None:
        self.closed = True


def _settings() -> AIServiceSettings:
    return AIServiceSettings(
        host="127.0.0.1",
        port=8001,
        internal_token=TOKEN,
        graph=Settings.from_env(),
        llm=LLMSettings(
            api_base="http://localhost:9999/v1",
            api_key="test-key",
            model="test-model",
            temperature=0.0,
            timeout=5.0,
        ),
    )


def _client(llm: Any | None = None) -> TestClient:
    return TestClient(
        create_app(
            retriever=_FakeRetriever(),
            llm=llm if llm is not None else _FakeLLM(),
            settings=_settings(),
        )
    )


def test_health_reports_neo4j_and_llm() -> None:
    with _client() as client:
        response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["neo4j"] == "ok"
    assert body["llm_configured"] is True


def test_retrieve_requires_internal_token() -> None:
    with _client() as client:
        response = client.post("/retrieve", json={"query": "七天无理由退货"})
    assert response.status_code == 401


def test_retrieve_returns_chunks_and_context() -> None:
    with _client() as client:
        response = client.post(
            "/retrieve",
            json={"query": "七天无理由退货", "top_k": 3},
            headers={"X-Internal-Token": TOKEN},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["query"] == "七天无理由退货"
    assert body["chunks"][0]["chunk_id"] == "return_policy#000"
    assert "七天无理由退货" in body["context"]


def test_answer_uses_llm_and_returns_citations() -> None:
    with _client() as client:
        response = client.post(
            "/answer",
            json={"query": "七天无理由退货", "include_context": True},
            headers={"X-Internal-Token": TOKEN},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "llm"
    assert "7 天内" in body["answer"]
    assert body["citations"][0]["heading"] == "七天无理由退货"
    assert body["context"]


def test_answer_falls_back_when_llm_fails() -> None:
    with _client(_FakeLLM(fail=True)) as client:
        response = client.post(
            "/answer",
            json={"query": "七天无理由退货"},
            headers={"X-Internal-Token": TOKEN},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "fallback"
    assert "知识库原文" in body["answer"]
    assert "消费者自签收" in body["answer"]


def test_blank_query_is_rejected() -> None:
    with _client() as client:
        response = client.post(
            "/retrieve",
            json={"query": "   "},
            headers={"X-Internal-Token": TOKEN},
        )
    assert response.status_code == 422


def test_chitchat_requires_token_and_uses_safe_llm_path() -> None:
    with _client() as client:
        unauthorized = client.post("/chat", json={"message": "你好"})
        response = client.post(
            "/chat",
            json={"message": "今天心情不错"},
            headers={"X-Internal-Token": TOKEN},
        )
    assert unauthorized.status_code == 401
    assert response.status_code == 200
    assert response.json()["mode"] == "llm"
    assert "陪你聊" in response.json()["answer"]


def test_chitchat_falls_back_when_llm_fails() -> None:
    with _client(_FakeLLM(fail=True)) as client:
        response = client.post(
            "/chat",
            json={"message": "你好"},
            headers={"X-Internal-Token": TOKEN},
        )
    assert response.status_code == 200
    assert response.json()["mode"] == "fallback"
    assert "我在呢" in response.json()["answer"]


class _RecordingResponse:
    status_code = 200

    def __init__(self) -> None:
        self.payload: dict[str, Any] = {}

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        return {"choices": [{"message": {"content": "OK"}}]}


class _RecordingClient:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.response = _RecordingResponse()

    def post(self, url: str, *, headers: Any = None, json: Any = None) -> _RecordingResponse:
        self.calls.append({"url": url, "headers": headers, "json": json})
        return self.response


def _llm(thinking: str = "") -> tuple[Any, _RecordingClient]:
    from services.ai_service.llm import OpenAICompatibleLLM

    client = _RecordingClient()
    settings = LLMSettings(
        api_base="http://localhost:9999/v1",
        api_key="test-key",
        model="deepseek-flash",
        temperature=0.0,
        timeout=5.0,
        thinking=thinking,
    )
    return OpenAICompatibleLLM(settings, client=client), client


def test_llm_omits_thinking_parameter_by_default() -> None:
    llm, client = _llm()
    assert llm.complete("ping") == "OK"
    assert "thinking" not in client.calls[0]["json"]


def test_llm_sends_thinking_parameter_when_configured() -> None:
    llm, client = _llm(thinking="disabled")
    assert llm.complete("ping") == "OK"
    assert client.calls[0]["json"]["thinking"] == {"type": "disabled"}
    assert client.calls[0]["json"]["model"] == "deepseek-flash"
