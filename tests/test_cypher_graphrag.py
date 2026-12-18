from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

import services.graphrag.generative as generative_module
from services.graphrag.cypher import (
    CypherValidationError,
    extract_json_object,
    validate_read_only_cypher,
)
from services.graphrag.generative import (
    CYPHER_CORRECTION_PROMPT,
    CYPHER_SYSTEM_PROMPT,
    ROUTER_SYSTEM_PROMPT,
    GenerativeGraphRAGRetriever,
)
from services.graphrag.store import Neo4jStore


def test_extract_json_object_from_markdown() -> None:
    assert extract_json_object('```json\n{"entities": []}\n```') == {"entities": []}


def test_read_only_cypher_gets_a_bounded_limit() -> None:
    query = validate_read_only_cypher("MATCH (p:Product) RETURN p.name AS name")
    assert query.endswith("LIMIT 25")


@pytest.mark.parametrize(
    "query",
    [
        "MATCH (p:Product) DETACH DELETE p",
        "MATCH (p:Product) SET p.price = 1 RETURN p",
        "MATCH (p:Product) RETURN p; MATCH (o:Order) RETURN o",
        "CALL dbms.procedures() YIELD name RETURN name",
        "MATCH (p:Product) RETURN p.name AS name LIMIT 1000",
    ],
)
def test_write_or_unbounded_cypher_is_rejected(query: str) -> None:
    with pytest.raises(CypherValidationError):
        validate_read_only_cypher(query)


class _FakeLLM:
    configured = True

    def __init__(self) -> None:
        self.calls: list[str] = []

    def complete(self, user_prompt: str, **kwargs: Any) -> str:
        system_prompt = kwargs["system_prompt"]
        self.calls.append(system_prompt)
        if system_prompt == ROUTER_SYSTEM_PROMPT:
            return '{"entities":[{"name":"AirPods Pro 2","label":"Product"}]}'
        if system_prompt == CYPHER_CORRECTION_PROMPT:
            return "MATCH (p:Product) WHERE p.sku = 'AP2' RETURN p.name AS name, p.sku AS sku"
        if system_prompt == CYPHER_SYSTEM_PROMPT:
            return "MATCH (p:Product) DELETE p"
        raise AssertionError("Unexpected prompt")


class _FakeStore:
    def __init__(self) -> None:
        self.explained: list[str] = []

    def entry_node_search(self, query: str, entities: dict, embedding: list[float], limit: int) -> list[dict]:
        return [{"element_id": "p1", "label": "Product", "name": "AirPods Pro 2"}]

    def explain_read_only(self, cypher: str) -> None:
        self.explained.append(cypher)

    def run_read_only(self, cypher: str) -> list[dict[str, Any]]:
        return [{"name": "AirPods Pro 2", "sku": "AP2"}]


class _FakeFallback:
    def __init__(self) -> None:
        self.store = _FakeStore()
        self.settings = SimpleNamespace(llm_cypher_enabled=True)

    def extract_entities(self, query: str) -> dict[str, list[str]]:
        return {"products": ["AirPods Pro 2"]}

    def _search_chunks(self, query: str, embedding: list[float], entities: dict, top_k: int, expand: bool) -> list[dict]:
        return [{"chunk_id": "c1", "title": "产品指南", "heading": "保修", "text": "以官方政策为准"}]

    def _build_facts(self, entities: dict) -> dict[str, Any]:
        return {}

    def _build_context(self, facts: dict, chunks: list[dict]) -> str:
        return "基础知识片段上下文"


class _FakeEmbedder:
    def encode_query(self, query: str) -> list[float]:
        return [0.1] * 512


def test_managed_transaction_receives_plain_cypher_string() -> None:
    class _Tx:
        def __init__(self) -> None:
            self.query = None

        def run(self, query: str):
            self.query = query
            return []

    class _Session:
        def __init__(self) -> None:
            self.tx = _Tx()

        def __enter__(self) -> "_Session":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute_read(self, work):
            return work(self.tx)

    session = _Session()
    store = object.__new__(Neo4jStore)
    store._session = lambda: session
    assert store.run_read_only("MATCH (p:Product) RETURN p LIMIT 1") == []
    assert session.tx.query == "MATCH (p:Product) RETURN p LIMIT 1"
    assert isinstance(session.tx.query, str)


def test_generative_graphrag_corrects_cypher_and_keeps_verified_results(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(generative_module, "get_embedder", lambda settings: _FakeEmbedder())
    fallback = _FakeFallback()
    llm = _FakeLLM()
    retriever = GenerativeGraphRAGRetriever(fallback, llm)

    result = retriever.retrieve("AirPods Pro 2 保修多久", top_k=3)

    assert CYPHER_CORRECTION_PROMPT in llm.calls
    assert fallback.store.explained
    assert result.facts["cypher_results"] == [{"name": "AirPods Pro 2", "sku": "AP2"}]
    assert "经校验的 GraphRAG 查询结果" in result.context
