"""API request and response models for the AI Service."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from services.graphrag.retriever import GraphRAGResult, RetrievedChunk


class RetrieveRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    top_k: int = Field(default=5, ge=1, le=10)
    expand: bool = True

    @field_validator("query")
    @classmethod
    def query_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("query must not be blank")
        return value


class AnswerRequest(RetrieveRequest):
    include_context: bool = False


class KnowledgeChunkResponse(BaseModel):
    chunk_id: str
    document_id: str
    policy_id: str
    title: str
    heading: str
    text: str
    chunk_index: int
    score: float
    vector_score: float
    lexical_score: float
    entity_boost: float
    source: str

    @classmethod
    def from_chunk(cls, chunk: RetrievedChunk) -> "KnowledgeChunkResponse":
        return cls(**chunk.to_dict())


class Citation(BaseModel):
    chunk_id: str
    title: str
    heading: str
    score: float


class RetrieveResponse(BaseModel):
    query: str
    entities: dict[str, list[str]]
    chunks: list[KnowledgeChunkResponse]
    facts: dict[str, Any]
    context: str

    @classmethod
    def from_result(cls, result: GraphRAGResult) -> "RetrieveResponse":
        return cls(
            query=result.query,
            entities=result.entities,
            chunks=[KnowledgeChunkResponse.from_chunk(chunk) for chunk in result.chunks],
            facts=result.facts,
            context=result.context,
        )


class AnswerResponse(BaseModel):
    query: str
    answer: str
    mode: Literal["llm", "fallback"]
    citations: list[Citation]
    entities: dict[str, list[str]]
    facts: dict[str, Any]
    context: str | None = None


class HealthResponse(BaseModel):
    status: str
    service: str = "ai-service"
    neo4j: str
    llm_configured: bool


class ChitChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("message must not be blank")
        return value


class ChitChatResponse(BaseModel):
    answer: str
    mode: Literal["llm", "fallback"]
