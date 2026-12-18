"""Settings for the FastAPI AI Service."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from services.graphrag.settings import Settings as GraphSettings

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env", override=False)


@dataclass(frozen=True)
class LLMSettings:
    """OpenAI-compatible chat completion configuration."""

    api_base: str
    api_key: str
    model: str
    temperature: float
    timeout: float
    thinking: str = ""

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.api_base and self.model)

    @classmethod
    def from_env(cls) -> "LLMSettings":
        return cls(
            api_base=os.getenv("LLM_API_BASE", "").rstrip("/"),
            api_key=os.getenv("LLM_API_KEY", ""),
            model=os.getenv("LLM_MODEL", ""),
            temperature=float(os.getenv("LLM_TEMPERATURE", "0") or 0),
            timeout=float(os.getenv("LLM_TIMEOUT", "30") or 30),
            thinking=os.getenv("LLM_THINKING", "").strip().lower(),
        )


@dataclass(frozen=True)
class AIServiceSettings:
    """Runtime settings shared by the AI Service routes."""

    host: str
    port: int
    internal_token: str
    graph: GraphSettings
    llm: LLMSettings

    @classmethod
    def from_env(cls) -> "AIServiceSettings":
        return cls(
            host=os.getenv("AI_SERVICE_HOST", "127.0.0.1"),
            port=int(os.getenv("AI_SERVICE_PORT", "8001")),
            internal_token=os.getenv("INTERNAL_API_TOKEN", ""),
            graph=GraphSettings.from_env(),
            llm=LLMSettings.from_env(),
        )
