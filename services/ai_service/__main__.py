"""Run the AI Service with ``python -m services.ai_service``."""

from __future__ import annotations

import uvicorn

from .settings import AIServiceSettings


def main() -> None:
    settings = AIServiceSettings.from_env()
    uvicorn.run(
        "services.ai_service.app:app",
        host=settings.host,
        port=settings.port,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
