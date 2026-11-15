"""Request and response models for the Web BFF."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

SESSION_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_-]{7,127}$"


class ChatRequest(BaseModel):
    session_id: str = Field(
        ...,
        min_length=8,
        max_length=128,
        pattern=SESSION_PATTERN,
        description="Browser-generated, stable conversation identifier",
    )
    message: str = Field(..., min_length=1, max_length=4000)

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("message must not be blank")
        return value


class QuickReply(BaseModel):
    title: str
    payload: str


class BotMessage(BaseModel):
    text: str = ""
    buttons: list[QuickReply] = Field(default_factory=list)
    image: str | None = None


class ChatResponse(BaseModel):
    session_id: str
    messages: list[BotMessage]
    took_ms: int


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str = "web-bff"
    rasa: Literal["ok", "error"]
    ai_service: Literal["ok", "error"]
