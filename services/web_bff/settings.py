"""Settings for the Web BFF."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
STATIC_DIR = Path(__file__).resolve().parent / "static"
load_dotenv(ROOT / ".env", override=False)


def _float_env(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)) or default)
    except ValueError:
        return default


@dataclass(frozen=True)
class WebSettings:
    """Runtime settings for the browser-facing service."""

    host: str = "127.0.0.1"
    port: int = 8080
    rasa_url: str = "http://127.0.0.1:5005"
    ai_service_url: str = "http://127.0.0.1:8001"
    internal_token: str = ""
    request_timeout: float = 60.0
    connect_timeout: float = 5.0
    static_dir: Path = STATIC_DIR

    @classmethod
    def from_env(cls) -> "WebSettings":
        return cls(
            host=os.getenv("WEB_HOST", "127.0.0.1"),
            port=int(os.getenv("WEB_PORT", "8080")),
            rasa_url=os.getenv("RASA_URL", "http://127.0.0.1:5005").rstrip("/"),
            ai_service_url=os.getenv(
                "AI_SERVICE_URL", "http://127.0.0.1:8001"
            ).rstrip("/"),
            internal_token=os.getenv("INTERNAL_API_TOKEN", ""),
            request_timeout=_float_env("BFF_REQUEST_TIMEOUT", 60.0),
            connect_timeout=_float_env("BFF_CONNECT_TIMEOUT", 5.0),
        )
